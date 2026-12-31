from typing import NamedTuple

from radiant.rtf.groups import Group, Word

CODECS = {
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

SUFFIXES = {
    "Baltic": "cp1257",
    "CE": "cp1250",
    "Cyr": "cp1251",
    "Greek": "cp1253",
    "Tur": "cp1254",
    "(Hebrew)": "cp1255",
    "(Arabic)": "cp1256",
    "(Vietnamese)": "cp1258",
}
"""Windows 给同一种字体的各种文字起的名字, 比字符集优先"""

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


def codec(page: int) -> str:
    """代码页用什么编码, Word 不认得的按西文读"""

    if page == 936:
        return CHINESE
    return f"cp{page}" if page in PAGES else WESTERN


def read_fonts(group: Group, default: str) -> dict[int, Font]:
    """字体表。多数字体自成一组, 也有连着写的

    文字用什么编码由字体决定, default 只用在什么都没说明的字体上
    """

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
                own = SUFFIXES.get(name.rpartition(" ")[2], own)
                # 名字是汉字的, 没写字符集也是中文字体
                guess = default if item.isascii() or charset == ANSI else CHINESE
                fonts[number] = Font(name, own or guess, charset == SYMBOL)
    return fonts
