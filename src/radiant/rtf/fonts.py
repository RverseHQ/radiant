from typing import NamedTuple

from radiant.rtf.groups import Group, Word, children, plain

CODECS = {
    2: "latin-1",
    77: "mac_roman",
    128: "cp932",
    129: "cp949",
    130: "johab",
    134: "gb18030",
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
    255: "cp437",
}
"""字体的字符集用什么编码, 没列的不说明编码"""

ANSI, SYMBOL = 0, 2
"""西文字体, 和符号字体的字符集, 后一种一个字节是一个图形"""

CHINESE = "gb18030"
WESTERN = "cp1252"

PAGES = {437, 850, 874, 932, 949, 950, *range(1250, 1259)}
"""Word 认得的代码页, 中文的除外"""


class Font(NamedTuple):
    """一种字体"""

    name: str
    codec: str
    is_symbol: bool = False


OLD_CODECS = {"mac": "mac_roman", "pc": "cp437", "pca": "cp850"}
"""没有代码页的老文件, 文件头里说明是哪种电脑存的"""


class Fonts:
    """字体表和文件头里关于编码的说明, 文字用什么编码由字体决定"""

    def __init__(self) -> None:
        self.fonts: dict[int, Font] = {}
        self.default = 0
        """没有说明字体的字用的"""
        self.declared = ""
        """文件头说明的编码"""
        self.western = WESTERN
        """西文字体的编码"""

    @property
    def codec(self) -> str:
        """和字体无关的字的编码。连字体表都没有时 Word 按系统的编码读, 这里当成中文系统"""

        return self.declared or (WESTERN if self.fonts else CHINESE)

    def find(self, number: int | None) -> Font:
        """某个编号的字体, 没有这个编号就是默认的"""

        return (
            self.fonts.get(self.default if number is None else number) or self.fonts.get(self.default) or Font("", self.codec)
        )

    def plain(self, group: Group) -> str:
        """组里的字, 不管样子"""

        return plain(group, self.codec)

    def inside(self, group: Group, name: str) -> str:
        """直接在里面的某一种组的字"""

        return "".join(map(self.plain, children(group, name)))

    def declare(self, name: str, number: int) -> None:
        """文件头里的一个控制字, 说明编码"""

        if name in OLD_CODECS:
            self.declared = self.western = OLD_CODECS[name]
        elif number:
            self.declared = codec(number)

    def read(self, table: Group) -> None:
        """字体表。文件头没说明编码, 又有中文字体, 就是中文文件"""

        self.fonts = read_fonts(table, self.western)
        if not self.declared and any(font.codec == CHINESE for font in self.fonts.values()):
            self.declared = self.western = CHINESE
            self.fonts = read_fonts(table, CHINESE)


def codec(page: int) -> str:
    """代码页用什么编码, Word 不认得的按西文读"""

    if page == 936:
        return CHINESE
    return f"cp{page}" if page in PAGES else WESTERN


def read_fonts(group: Group, default: str) -> dict[int, Font]:
    """字体表里的字体, 多数自成一组, 也有连着写的。default 是什么都没说明时的编码"""

    fonts: dict[int, Font] = {}
    number, own, charset = 0, "", None
    for item in [item for child in group for item in (child if isinstance(child, Group) else [child])]:
        match item:
            case Word("f", n):
                number, own, charset = n or 0, "", None
            case Word("fcharset", n):
                own, charset = CODECS.get(n or 0, ""), n
            case Word("cpg", n):
                own = own or codec(n or 0)
            case bytes() if number not in fonts:
                name = item.decode(own or CHINESE, "replace").strip(" ;")
                # 名字是汉字的, 没写字符集也是中文字体
                guess = default if item.isascii() or charset == ANSI else CHINESE
                fonts[number] = Font(name, own or guess, charset == SYMBOL)
    return fonts
