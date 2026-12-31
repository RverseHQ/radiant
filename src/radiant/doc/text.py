import struct
from bisect import bisect_right
from collections.abc import Iterator
from itertools import accumulate, pairwise
from typing import NamedTuple

from radiant.doc.binary import block, number, split_places
from radiant.doc.compound import streams
from radiant.doc.settings import STYLE, Settings, lengthen, read_settings
from radiant.errors import EncryptedError, UnsupportedError

STORIES = "body", "footnotes", "margins", "macros", "comments", "endnotes", "boxes", "margin_boxes"
"""全文依次分成这几部分: 正文, 脚注, 页眉页脚, 宏, 批注, 尾注, 文本框, 页眉页脚里的文本框"""

GUARDED = "margins", "boxes", "margin_boxes"
"""这几部分的每一条后面都多一个空段落, Word 不显示"""

TABLES = {
    "styles": (1, 0),
    "footnote_marks": (2, 2),
    "footnotes": (3, 0),
    "comment_marks": (4, 30),
    "comments": (5, 0),
    "sections": (6, 12),
    "margins": (11, 0),
    "characters": (12, 4),
    "paragraphs": (13, 4),
    "fonts": (15, 0),
    "options": (31, 0),
    "pieces": (33, 8),
    "comment_authors": (36, 0),
    "comment_range_names": (37, 0),
    "comment_ranges": (42, 4),
    "comment_range_ends": (43, 0),
    "drawing_marks": (40, 26),
    "margin_drawing_marks": (41, 26),
    "endnote_marks": (46, 2),
    "endnotes": (47, 0),
    "drawings": (50, 0),
    "boxes": (56, 22),
    "margin_boxes": (58, 22),
    "series": (73, 0),
    "lists": (74, 0),
}
"""除了字, 其余的内容都是一张张表。这里是每张表在文件头里排第几, 如果列的是位置, 每个位置附带几个字节"""

WORD_97 = 0xC1
"""从这个版本起才是现在的格式"""

PAGE = 512
"""字和段落的设置按这么大一页存放"""

NO_SETTINGS = b"\0\1\0\0"
"""没有存设置的地方当成这样: 长度是 0, 段落的样式也是 0"""


class Piece(NamedTuple):
    """连续存放的一段字。快速保存只在文件末尾添字, 所以全文由打乱的很多段拼成"""

    start: int
    """从全文的第几个字开始"""
    end: int
    offset: int
    """在文件里的位置"""
    width: int
    """一个字占几个字节"""
    changes: bytes
    """快速保存时改的设置, 盖在原来的上面"""


class Text:
    """文件里全部的字连成一串, 和描述它们的各张表"""

    def __init__(self, data: bytes) -> None:
        files = streams(data)
        if "encryptedpackage" in files or "\tdrmcontent" in files:  # 后一种要在权限服务器上登录
            raise EncryptedError("文件有密码")
        if "worddocument" not in files:
            raise UnsupportedError("是旧版 Office 格式, 不是 Word 文档")

        self.main = files["worddocument"]
        if number(self.main[2:4]) < WORD_97:
            raise UnsupportedError("是 Word 95 或更早的格式")
        flags = self.main[11]
        if flags & 1:
            raise EncryptedError("文件有密码")

        self.tables = files["1table" if flags & 2 else "0table"]
        self.data = files.get("data", b"")
        self.starts = dict(zip(STORIES, accumulate(struct.unpack_from("<7I", self.main, 76), initial=0)))
        """各部分从哪里开始"""
        self.pieces = list(self.read_pieces())
        self.characters = "".join(map(self.decode, self.pieces))

    def place(self, name: str) -> tuple[int, int]:
        """一张表的起点和长度, 文件头里从 154 起挨个写着"""

        return struct.unpack_from("<2I", self.main, 154 + TABLES[name][0] * 8)

    def table(self, name: str) -> bytes:
        """一张表"""

        start, size = self.place(name)
        return self.tables[start : start + size]

    def places(self, name: str) -> tuple[tuple[int, ...], list[bytes]]:
        """一张表里的各个位置, 和相邻两个位置之间附带的内容"""

        return split_places(self.table(name), TABLES[name][1])

    def ranges(self, name: str) -> list[tuple[int, int]]:
        """某一部分里的每一条, 比如每条脚注, 从哪里到哪里, 不算看不见的收尾段落"""

        begin, guard = self.starts[name], name in GUARDED
        return [(begin + start, begin + end - guard) for start, end in pairwise(self.places(name)[0])]

    def read_pieces(self) -> Iterator[Piece]:
        """分段表, 前面是各段引用的设置"""

        data = self.table("pieces")
        changes = []
        at = 0
        while data[at] == 1:
            changes.append(block(data, at + 1))
            at += 3 + len(changes[-1])

        starts, details = split_places(data[at + 5 :], TABLES["pieces"][1])
        for (start, end), detail in zip(pairwise(starts), details):
            offset, change = struct.unpack_from("<IH", detail, 2)
            is_narrow = offset & 0x40000000
            offset &= 0x3FFFFFFF
            offset, width = (offset // 2, 1) if is_narrow else (offset, 2)
            yield Piece(start, end, offset, width, changes[change >> 1] if change & 1 else lengthen(change))

    def decode(self, piece: Piece) -> str:
        """一段字。生僻字占两个位置, 先拆着放, 位置才对得上"""

        size = piece.end - piece.start
        data = self.main[piece.offset : piece.offset + size * piece.width]
        if piece.width == 1:
            return data.decode("cp1252", "replace")
        text = data.decode("utf-16-le", "surrogatepass")  # 一个字可能正好拆在两段里
        return text if len(text) == size else "".join(map(chr, struct.unpack(f"<{size}H", data)))

    def read_pages(self, name: str) -> Iterator[tuple[int, bytes]]:
        """按页存放的设置: 从文件的哪里开始, 是什么"""

        is_paragraph = name == "paragraphs"
        width = 13 if is_paragraph else 1  # 每段还附带 12 个没用的字节
        for page_number in self.places(name)[1]:
            at = (number(page_number) & 0x3FFFFF) * PAGE  # 只有低 22 位是页号
            page = self.main[at : at + PAGE]
            count = page[-1]
            starts = struct.unpack_from(f"<{count}I", page)
            for start, half in zip(starts, page[count * 4 + 4 :: width]):
                content = page[half * 2 :] if half else NO_SETTINGS
                yield start, read_paragraph(content) if is_paragraph else content[1 : 1 + content[0]]

    def stretches(self, name: str) -> Iterator[tuple[int, int, Settings]]:
        """依次给出设置相同的每一段字从哪里到哪里, 是什么设置。name 是按字还是按段落"""

        offsets, contents = zip(*self.read_pages(name), (1 << 32, b""))
        known: dict[bytes, Settings] = {}
        for piece in self.pieces:
            n = max(bisect_right(offsets, piece.offset) - 1, 0)
            start = piece.start
            while start < piece.end:
                end = min(piece.start + (offsets[n + 1] - piece.offset) // piece.width, piece.end)
                data = contents[n] + piece.changes
                if data not in known:
                    known[data] = read_settings(data, self.data)
                if start < end:
                    yield start, end, known[data]
                    start = end
                n += 1


def read_paragraph(data: bytes) -> bytes:
    """一个段落的样式和设置。长度按双字节计, 内容是奇数个字节时算上长度自己, 是偶数时前面多一个 0"""

    return STYLE + (data[1 : data[0] * 2] if data[0] else data[2 : 2 + data[1] * 2])
