import re
import struct
from bisect import bisect_right
from functools import cached_property

from radiant.doc.binary import block, number, split_places
from radiant.doc.settings import STYLE, Settings, read_settings
from radiant.doc.settings95 import modern_settings
from radiant.doc.text import PAGE, TABLES, Text

STYLE_HEAD = 8
"""样式固定长度的开头占几个字节"""

LATER = {"comment_range_names", "comment_ranges", "comment_range_ends"}
"""那时没有的表"""

MOVED = {"drawing_marks": 38, "margin_drawing_marks": 39}
"""在文件头里换过位置的表"""

DETAILS = {
    "characters": 2,
    "paragraphs": 2,
    "comment_marks": 20,
    "drawing_marks": 6,
    "margin_drawing_marks": 6,
    "boxes": 0,
    "margin_boxes": 0,
}
"""这几张表每个位置附带的内容和现在不一样长"""

WESTERN = "cp1252"
"""西文的编码"""

ENCODINGS = {
    77: "mac_roman",
    128: "cp932",
    129: "cp949",
    134: "gbk",
    136: "cp950",
    161: "cp1253",
    162: "cp1254",
    163: "cp1258",
    177: "cp1255",
    178: "cp1256",
    186: "cp1257",
    204: "cp1251",
    222: "cp874",
    238: "cp1250",
}
"""那时的字用各国自己的编码存, 是哪一种要看字体的字符集, 没列的是西文"""

CHINESE = re.compile(rb"(?:[\x00-\x7f]++|[\xa1-\xf7][\xa1-\xfe])*+")
"""全文的字节不是英文就是两两成对的国标汉字, 那么即使字体没写明, 也是中文"""

EAST_ASIAN = "cp932", "cp949", "gbk", "cp950"
"""一个字可能占两个字节的编码"""


class Text95(Text):
    """Word 6 和 95 存的文件, 结构和现在的一样, 只是写法更短, 在这里翻译成现在的写法"""

    SIZES_AT = 52
    TABLE_ENTRY = 8
    """文件头里一张表的位置和长度占几个字节"""
    PARAGRAPH_ENTRY = 7

    def __init__(self, files: dict[str, bytes]) -> None:
        main = files["worddocument"]
        self.is_wide = bool(main[11] & 0x10)
        """东亚版存的文件, 每个字都占两个字节"""
        super().__init__(files | {"0table": main, "1table": main, "data": main})  # 那时全都存在一起

    def place(self, name: str) -> tuple[int, int]:
        """一张表的起点和长度, 文件头里从 88 起挨个写着, 第 38 张前面隔了 10 个字节"""

        n = MOVED.get(name, TABLES[name][0])
        return struct.unpack_from("<2I", self.main, 88 + n * self.TABLE_ENTRY + (10 if n >= 38 else 0))

    def table(self, name: str) -> bytes:
        """一张表"""

        if name in LATER:
            return b""

        data = super().table(name)
        match name:
            case "pieces" if not data:  # 没有快速保存过, 全文就是一段
                start, stop, *sizes = struct.unpack_from("<2I20x8I", self.main, 24)
                size = min(sum(sizes), (stop - start) // self.locate(start)[1])  # Word 1 会多算几个字
                return bytes([2]).ljust(self.PIECES_HEAD, b"\0") + struct.pack("<2IHIH", 0, size, 0, start, 0)
            case "styles":
                head = struct.pack("<3H", 4, len(self.old_styles), STYLE_HEAD)
                return head + b"".join(map(modern_style, self.old_styles))
            case "fonts":
                names = [font[5:].decode(encoding, "replace") for font, encoding in zip(self.fonts, self.encodings.values())]
                return bytes(4) + b"".join(bytes([39 + len(name) * 2, *bytes(39)]) + name.encode("utf-16-le") for name in names)
            case "comment_authors":
                return b"".join(
                    struct.pack("<H", len(name)) + name.decode(WESTERN).encode("utf-16-le") for name in strings(data)
                )
        return data

    def places(self, name: str) -> tuple[tuple[int, ...], list[bytes]]:
        """一张表里的各个位置, 和相邻两个位置之间附带的内容"""

        starts, details = split_places(self.table(name), DETAILS.get(name, TABLES[name][1]))
        if name == "comment_marks":
            details = [bytes(10) + detail for detail in details]  # 开头的缩写后来加长了 10 个字节
        return starts, details

    def drawings(self) -> dict[int, list[int]]:
        """全部图形, 只写着各有几个文本框, 框依次分给它们。图形的编号就是它存的位置"""

        found = {}
        for name in MOVED:
            used = 0
            for detail in self.places(name)[1]:
                count = number(detail[4:])
                found[number(detail[:4])] = [*range(used + 1, used + count + 1)]
                used += count
        return found

    def ranges(self, name: str) -> list[tuple[int, int]]:
        """某一部分里的每一条。页眉页脚只存了用到的几种, 其余的补成空的"""

        found = super().ranges(name)
        if name != "margins":
            return found

        ends, details = self.places("sections")
        sections = (self.read_section(end, about) for end, about in zip(ends[1:], details))
        kinds = [self.table("options")[1], *(section.get("margin_kinds", 0) for section in sections)]
        existing = iter(found)
        return [next(existing, (0, 0)) if kind >> n & 1 else (0, 0) for kind in kinds for n in range(6)]

    def page_numbers(self, name: str) -> list[int]:
        """按字或按段落的设置存在哪几页。表里没写全的话, 这些页是连着的"""

        listed = [number(page) for page in self.places(name)[1]]
        pages = struct.unpack_from("<4H", self.main, 90 + 38 * self.TABLE_ENTRY)
        first, count = pages[name == "paragraphs" :: 2]
        is_short = len(listed) < count and (first + count) * PAGE <= len(self.main)  # Word 1 这里写的是别的
        return [*range(first, first + count)] if is_short else listed

    def locate(self, offset: int) -> tuple[int, int]:
        """一段字的位置, 和一个字占几个字节"""

        return offset, 2 if self.is_wide else 1

    def translate(self, settings: bytes) -> bytes:
        """文件里的一串设置, 换成现在的写法"""

        return modern_settings(settings)

    def read_paragraph(self, data: bytes) -> bytes:
        """一个段落的样式和设置, 长度按双字节计, 不算自己"""

        return STYLE + data[1:3] + modern_settings(data[3 : 1 + data[0] * 2])

    @cached_property
    def fonts(self) -> list[bytes]:
        """各个字体, 第四个字节是字符集, 名字从第六个开始"""

        return strings(super().table("fonts")[2:])

    @cached_property
    def encodings(self) -> dict[int, str]:
        """用各个字体的字是什么编码"""

        return {n: ENCODINGS.get(font[3], WESTERN) for n, font in enumerate(self.fonts)}

    @cached_property
    def old_styles(self) -> list[tuple[bytes, list[bytes]]]:
        """各个样式固定长度的开头, 和一两串已经换成现在写法的设置"""

        data = super().table("styles")
        styles = []
        at = 2 + number(data[:2])
        for _ in range(number(data[2:4])):
            content = block(data, at)
            styles.append(read_style(content) if content else (b"", []))
            at += 2 + len(content)
        return styles

    @cached_property
    def styles(self) -> dict[int, Settings]:
        """各个样式的设置, 连同继承来的"""

        def resolve(n: int) -> Settings:
            head, contents = self.old_styles[n]
            base = number(head[2:4]) >> 4
            inherited = resolve(base) if head and base < len(self.old_styles) else {}
            return inherited | read_settings(b"".join(contents))

        return {n: resolve(n) for n in range(len(self.old_styles))}

    def read_characters(self) -> str:
        """全部的字"""

        data = b"".join(
            self.main[piece.offset : piece.offset + (piece.end - piece.start) * piece.width] for piece in self.pieces
        )
        if self.is_wide:
            encoding = next((encoding for encoding in self.encodings.values() if encoding in EAST_ASIAN), WESTERN)
            return "".join(wide_character(code, encoding) for (code,) in struct.iter_unpack("<H", data))

        encodings = self.encodings
        if CHINESE.fullmatch(data):
            encodings = {n: "gbk" if encoding == WESTERN else encoding for n, encoding in encodings.items()}
        paragraphs = [*self.stretches("paragraphs")]
        ends = [end for _, end, _ in paragraphs]
        texts = []
        for start, end, look in self.stretches("characters"):
            if "rStyle" in look:
                look = self.styles.get(look["rStyle"], {}) | look
            while start < end:
                n = bisect_right(ends, start)
                stop = end if "font" in look else min(end, ends[n])
                font = (self.styles.get(paragraphs[n][2]["pStyle"], {}) | look).get("font", 0)
                texts.append(decode(data[start:stop], encodings.get(font, WESTERN)))
                start = stop
        return "".join(texts)


def strings(data: bytes) -> list[bytes]:
    """一个接一个的字符串, 前面一个字节是长度"""

    found = []
    at = 0
    while at < len(data):
        found.append(data[at + 1 : at + 1 + data[at]])
        at += 1 + data[at]
    return found


def decode(data: bytes, encoding: str) -> str:
    """一段字。占两个字节的字后面补一个看不见的, 位置才对得上"""

    text = data.decode(encoding, "replace")
    if len(text) == len(data):
        return text
    return "".join(character.ljust(len(character.encode(encoding, "replace")), "\0") for character in text)


def wide_character(code: int, encoding: str) -> str:
    """东亚版存的一个字, 高位是 0x10 的是西文。东亚字的低位不会小于 0x40, 小的话高位没有意义"""

    high, low = divmod(code, 256)
    if low < 0x40:
        return chr(low)
    if high == 0x10:
        return bytes([low]).decode(WESTERN, "replace")
    return bytes([high, low] if high else [low]).decode(encoding, "replace")[0]


def read_style(data: bytes) -> tuple[bytes, list[bytes]]:
    """一个样式: 固定长度的开头, 名字, 段落样式才有的一串段落设置, 一串文字设置"""

    at = STYLE_HEAD + 2 + data[STYLE_HEAD]
    contents = []
    for _ in range(number(data[4:6]) & 0xF):
        at += at % 2
        content = block(data, at)
        at += 2 + len(content)
        contents.append(content)
    if len(contents) == 2:
        contents[0] = contents[0][2:]  # 前两个字节是样式自己
    return data[:STYLE_HEAD], [*map(modern_settings, contents)]


def modern_style(style: tuple[bytes, list[bytes]]) -> bytes:
    """一个样式, 名字用不着, 写成空的"""

    head, contents = style
    if not head:
        return bytes(2)
    if len(contents) == 2:
        contents = [bytes(2) + contents[0], contents[1]]
    data = head + bytes(4)
    for content in contents:
        data += struct.pack("<H", len(content)) + content + bytes(len(content) % 2)
    return struct.pack("<H", len(data)) + data
