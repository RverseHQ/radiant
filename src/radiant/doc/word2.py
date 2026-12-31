import re
import struct
from functools import cached_property

from radiant.doc.binary import number, split_places
from radiant.doc.settings import STYLE, Settings, read_settings
from radiant.doc.settings95 import modern_settings
from radiant.doc.styles import HEADINGS, PARAGRAPH, TITLE
from radiant.doc.text import TABLES, Text
from radiant.doc.word95 import Text95, strings

RENUMBERED = {2: 4, 20: 21} | {n: n + 25 for n in range(58, 146)} | {n: n + 36 for n in range(146, 220)}
"""设置的代码后来往后挪过。头两个是值的长度变了, 用不着, 换成长度相同的好跳过去"""

SWITCHES = {2: 0x0800, 7: 0x083C, 8: 0x0801, 9: 0x0855, 10: 0x0837, 11: 0x080A}
"""字的样子开头是一排开关, 要看的几个排第几, 和现在的代码"""

SPECIAL = 1 << 9
"""开关里的“这个字有特殊含义”"""

SECTION = 6
"""每一节附带几个字节"""

MARK = re.compile("[\r\x07][\n\x07]")
"""段落和格子的结尾, 那时占两个字"""


class Text2(Text95):
    """Word 1 和 2 存的文件, 比 Word 95 的更短更少, 样式只看是不是标题"""

    TABLE_ENTRY = 6
    PIECES_HEAD = 3
    PARAGRAPH_ENTRY = 1

    def place(self, name: str) -> tuple[int, int]:
        """一张表的起点和长度"""

        n = TABLES[name][0]
        if n >= 38:
            return 0, 0  # 那时没有

        start, size = struct.unpack_from("<IH", self.main, 88 + n * self.TABLE_ENTRY)
        return start, number(self.main[start : start + 2]) if name == "fonts" else size  # 字体表的长度有时只写在自己开头

    def places(self, name: str) -> tuple[tuple[int, ...], list[bytes]]:
        """一张表里的各个位置, 和相邻两个位置之间附带的内容"""

        return split_places(self.table(name), SECTION) if name == "sections" else super().places(name)

    def read_section(self, end: int, about: bytes) -> Settings:
        """一节的设置, 前面一个字节是长度"""

        at = number(about[2:6])
        size = number(self.main[at : at + 1])
        return read_settings(self.translate(self.main[at + 1 : at + 1 + size]))

    def translate(self, settings: bytes) -> bytes:
        """文件里的一串设置, 换成现在的写法"""

        return modern_settings(settings, RENUMBERED)

    def read_look(self, data: bytes) -> bytes:
        """一段字的样子, 那时不是一个个设置, 是固定的结构, 后面没改的省掉: 一排开关, 字体, 字号等, 图片的位置"""

        flags = number(data[:2])
        look = b"".join(struct.pack("<HB", code, 1) for n, code in SWITCHES.items() if flags >> n & 1)
        if len(data) >= 4:
            look += struct.pack("<H2s", 0x4A4F, data[2:4])
        if flags & SPECIAL and len(data) >= 18:
            look += struct.pack("<H4s", 0x6A03, data[14:18])
        return look

    def read_paragraph(self, data: bytes) -> bytes:
        """一个段落的样式和设置。正文是 0, 标题从 255 往下数, 自己建的从 1 往上数"""

        style = data[1] if data[0] else 0
        style = 256 - style if 256 - style in HEADINGS else style and style + len(HEADINGS)
        return STYLE + struct.pack("<H", style) + self.translate(data[8 : 1 + data[0] * 2])

    def read_characters(self) -> str:
        """全部的字, 段落和格子的结尾换成现在的一个字, 前面留个看不见的占位置"""

        return MARK.sub(lambda mark: "\0\x07" if "\x07" in mark[0] else "\0\r", super().read_characters())

    @cached_property
    def fonts(self) -> list[bytes]:
        """各个字体, 写成 Word 95 的样子"""

        return [bytes(3) + font[1:2] + bytes(1) + font[2:] for font in strings(Text.table(self, "fonts")[2:])]

    @cached_property
    def old_styles(self) -> list[tuple[bytes, list[bytes]]]:
        """正文, 各级标题, 和自己建的, 其中只有叫 Title 的是标题"""

        no_base = 0xFFF
        builtin = [0, *HEADINGS, *(TITLE if name == b"Title" else 0 for name in self.style_names)]
        kinds = [PARAGRAPH | no_base << 4, *[PARAGRAPH] * len(builtin)]
        return [(struct.pack("<4H", n, kind, 2, 0), [b"", b""]) for n, kind in zip(builtin, kinds)]

    @cached_property
    def style_names(self) -> list[bytes]:
        """自己建的样式的名字, 前面还有内置的, 开头写着有几个"""

        data = Text.table(self, "styles")
        names = []
        at = 4
        while at < 2 + number(data[2:4]):
            size = data[at] % 255  # 255 是这个位置没有样式
            names.append(data[at + 1 : at + 1 + size])
            at += 1 + size
        return names[number(data[:2]) + 1 :]
