import struct
from bisect import bisect_right
from collections.abc import Iterator
from functools import cached_property
from itertools import accumulate, islice, pairwise
from typing import Any, ClassVar, NamedTuple

from radiant.doc.binary import block, blocks, number, split_places, strings
from radiant.doc.drawings import drawings
from radiant.doc.settings import STYLE, Settings, lengthen, read_settings
from radiant.errors import DamagedError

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

PAGE = 512
"""字和段落的设置按这么大一页存放"""

NO_SETTINGS = b"\0\1\0\0"
"""没有存设置的地方当成这样: 长度是 0, 段落的样式也是 0"""


PARAGRAPH, CHARACTER = 1, 2
"""两种样式, 其余的是表格和列表样式"""


class Style(NamedTuple):
    """样式表里的一个样式"""

    builtin: int
    """内置样式的编号"""
    base: int
    """继承样式表里的第几个"""
    paragraph: bytes = b""
    """段落的设置"""
    look: bytes = b""
    """文字的设置"""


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


class Word97:
    """Word 97 和之后存的文件: 全部的字连成一串, 和描述它们的各张表"""

    SIZES_AT = 76
    """文件头里从哪里起写着各部分有多少个字"""
    PIECES_HEAD = 5
    """分段表前面的种类和长度占几个字节"""
    NAME_WIDTH = 2
    """样式的名字一个字占几个字节, 前面的长度和后面的 0 也各占这么多"""
    PARAGRAPH_ENTRY = 13
    """一页里每个段落占几个字节, 第一个是设置在哪里, 其余的没用"""
    AUTHOR_AT = 20
    """每个批注标记附带的内容里, 从哪里起写着是第几个人写的"""
    DETAILS: ClassVar[dict[str, int]] = {}
    """这一版里附带的内容和 TABLES 写的不一样长的表"""

    def __init__(self, files: dict[str, bytes]) -> None:
        self.main = files["worddocument"]
        self.tables = files["1table" if self.main[11] & 2 else "0table"]
        self.data = files.get("data", b"")
        self.starts = dict(zip(STORIES, accumulate(struct.unpack_from("<7I", self.main, self.SIZES_AT), initial=0)))
        """各部分从哪里开始"""
        self.pieces = list(self.read_pieces())
        if sum(piece.end - piece.start for piece in self.pieces) > len(self.main):  # 坏文件里很多段可以指着同一处
            raise DamagedError("字比文件还多")
        self.characters = self.read_characters()

    def read_characters(self) -> str:
        """全部的字。别的软件会留下换行符, Word 显示成空格"""

        return "".join(map(self.decode, self.pieces)).replace("\n", " ")

    def place(self, name: str) -> tuple[int, int]:
        """一张表的起点和长度, 文件头里从 154 起挨个写着"""

        return struct.unpack_from("<2I", self.main, 154 + TABLES[name][0] * 8)

    def table(self, name: str) -> bytes:
        """一张表"""

        start, size = self.place(name)
        return self.tables[start : start + size]

    def places(self, name: str) -> tuple[tuple[int, ...], list[bytes]]:
        """一张表里的各个位置, 和相邻两个位置之间附带的内容"""

        return split_places(self.table(name), self.DETAILS.get(name, TABLES[name][1]))

    def ranges(self, name: str) -> list[tuple[int, int]]:
        """某一部分里的每一条, 比如每条脚注, 从哪里到哪里, 不算看不见的收尾段落"""

        begin, guard = self.starts[name], name in GUARDED
        return [(begin + start, begin + end - guard) for start, end in pairwise(self.places(name)[0])]

    def drawings(self) -> dict[int, list[int]]:
        """全部图形的编号, 和里面的图片与文本框"""

        return drawings(self.table("drawings"))

    @cached_property
    def fonts(self) -> list[str]:
        """各个字体的名字"""

        fonts = strings(self.table("fonts")[4:])
        return [font[39:].decode("utf-16-le", "replace").partition("\0")[0] for font in fonts]

    @cached_property
    def styles(self) -> list[Style | None]:
        """样式表, 有的位置空着"""

        data = self.table("styles")
        head = number(data[4:6])
        styles = islice(blocks(data, 2 + number(data[:2])), number(data[2:4]))
        return [self.read_style(style, head) if style else None for style in styles]

    def read_style(self, data: bytes, head: int) -> Style:
        """一个样式: 固定长度的开头, 名字, 段落样式才有的一串段落设置, 一串文字设置"""

        builtin, kind, count = struct.unpack_from("<3H", data)
        at = head + (2 + number(data[head : head + self.NAME_WIDTH])) * self.NAME_WIDTH
        settings = []
        for _ in range(count & 0xF):
            at += at % 2
            settings.append(block(data, at))
            at += 2 + len(settings[-1])

        paragraph, look = b"", b""
        if kind & 0xF == PARAGRAPH:
            paragraph, look = settings[0][2:], settings[1]  # 前两个字节是样式自己
        elif kind & 0xF == CHARACTER:
            look = settings[0]
        return Style(builtin & 0xFFF, kind >> 4, self.translate(paragraph), self.translate(look))

    def authors(self) -> list[str]:
        """写过批注的人"""

        return [name.decode("utf-16-le", "replace") for name in blocks(self.table("comment_authors"), unit=2)]

    def read_pieces(self) -> Iterator[Piece]:
        """分段表, 前面是各段引用的设置"""

        data = self.table("pieces")
        changes = []
        at = 0
        while data[at] == 1:
            change = block(data, at + 1)
            changes.append(self.translate(change))
            at += 3 + len(change)

        starts, details = split_places(data[at + self.PIECES_HEAD :], TABLES["pieces"][1])
        for (start, end), detail in zip(pairwise(starts), details):
            offset, change = struct.unpack_from("<IH", detail, 2)
            offset, width = self.locate(offset)
            yield Piece(start, end, offset, width, changes[change >> 1] if change & 1 else lengthen(change))

    def locate(self, offset: int) -> tuple[int, int]:
        """一段字真正的位置, 和一个字占几个字节"""

        is_narrow = offset & 0x40000000
        offset &= 0x3FFFFFFF
        return (offset // 2, 1) if is_narrow else (offset, 2)

    def translate(self, settings: bytes) -> bytes:
        """文件里的一串设置, 换成现在的写法"""

        return settings

    def decode(self, piece: Piece) -> str:
        """一段字。生僻字占两个位置, 先拆着放, 位置才对得上"""

        size = piece.end - piece.start
        data = self.main[piece.offset : piece.offset + size * piece.width]
        if piece.width == 1:
            return data.decode("cp1252", "replace")
        text = data.decode("utf-16-le", "surrogatepass")  # 一个字可能正好拆在两段里
        return text if len(text) == size else "".join(map(chr, struct.unpack(f"<{size}H", data)))

    def read_pages(self, name: str) -> tuple[list[int], list[bytes]]:
        """按页存放的设置: 各从文件的哪里开始, 是什么"""

        offsets, contents = [], []
        is_paragraph = name == "paragraphs"
        width = self.PARAGRAPH_ENTRY if is_paragraph else 1
        for page_number in self.page_numbers(name):
            page = self.main[page_number * PAGE : (page_number + 1) * PAGE]
            count = page[-1]
            places = page[count * 4 + 4 :: width][:count]
            known = {}  # 相同的设置一页里只存一份, 大家指着它
            for half in {*places}:
                content = page[half * 2 :] if half else NO_SETTINGS
                known[half] = self.read_paragraph(content) if is_paragraph else self.read_look(content[1 : 1 + content[0]])
            offsets += struct.unpack_from(f"<{count}I", page)[: len(places)]
            contents += map(known.__getitem__, places)
        return offsets, contents

    def read_look(self, data: bytes) -> bytes:
        """一段字的设置"""

        return self.translate(data)

    def page_numbers(self, name: str) -> list[int]:
        """按字或按段落的设置存在哪几页, 只有低 22 位是页号"""

        return [number(page) & 0x3FFFFF for page in self.places(name)[1]]

    def read_paragraph(self, data: bytes) -> bytes:
        """一个段落的样式和设置。长度按双字节计, 内容是奇数个字节时算上长度自己, 是偶数时前面多一个 0"""

        return STYLE + (data[1 : data[0] * 2] if data[0] else data[2 : 2 + data[1] * 2])

    @cached_property
    def sections(self) -> list[tuple[int, Settings]]:
        """每一节到哪里为止, 和它的设置"""

        ends, details = self.places("sections")
        return [(end, self.read_section(end, about)) for end, about in zip(ends[1:], details)]

    def read_section(self, end: int, about: bytes) -> Settings:
        """一节的设置, about 里写着位置。快速保存时改的写在这一节结尾所在的那段字上"""

        change = next((piece.changes for piece in self.pieces if piece.start < end <= piece.end), b"")
        return read_settings(self.translate(block(self.main, number(about[2:6]))) + change)

    def stretches(self, name: str) -> Iterator[tuple[int, int, Settings]]:
        """依次给出设置相同的每一段字从哪里到哪里, 是什么设置。name 是按字还是按段落"""

        offsets, contents = self.read_pages(name)
        offsets.append(1 << 32)
        alike: dict[tuple[tuple[str, Any], ...], Settings] = {}
        """读出来相同的设置用同一个, 后面不用再比内容"""
        known: dict[bytes, Settings] = {}
        for piece in self.pieces:
            n = max(bisect_right(offsets, piece.offset) - 1, 0)
            start = piece.start
            while start < piece.end:
                end = min(piece.start + (offsets[n + 1] - piece.offset) // piece.width, piece.end)
                if start < end:
                    data = contents[n] + piece.changes
                    if data not in known:
                        settings = read_settings(data, self.data)
                        known[data] = alike.setdefault((*settings.items(),), settings)
                    yield start, end, known[data]
                    start = end
                n += 1
