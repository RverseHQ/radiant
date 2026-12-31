from typing import NamedTuple

from radiant.rtf.groups import Group, Word

CHARSETS = {
    0: 1252,
    77: 10000,
    128: 932,
    129: 949,
    130: 1361,
    134: 936,
    136: 950,
    161: 1253,
    162: 1254,
    163: 1258,
    177: 1255,
    178: 1256,
    186: 1257,
    204: 1251,
    222: 874,
    238: 1250,
    255: 437,
}
"""字体的字符集对应的代码页, 没列的跟着整份文档"""

SYMBOL = 2
"""符号字体的字符集, 一个字节是一个图形"""

CODECS = {0: "cp1252", 1361: "johab", 10000: "mac_roman", 65001: "utf-8"}
"""代码页在 Python 里的名字, 没列的是 cp 加数字"""


class Font(NamedTuple):
    """一种字体"""

    name: str
    codec: str
    is_symbol: bool = False


def codec(page: int) -> str:
    """代码页的解码器"""

    name = CODECS.get(page, f"cp{page}")
    try:
        b"".decode(name)
    except LookupError:
        return "cp1252"
    return name


def plain(group: Group, codec: str) -> str:
    """组里的字, 不管样子"""

    text, fallback, skipping = "", 1, 0
    for item in group:
        if isinstance(item, bytes):
            text += item[skipping:].decode(codec, "replace")
            skipping = 0
        elif isinstance(item, Group):
            text += plain(item, codec)
        elif item.name == "uc":
            fallback = item.number or 0
        elif item.name == "u":
            text += chr((item.number or 0) & 0xFFFF)
            skipping = fallback
    return text


def read_fonts(group: Group, default: str) -> dict[int, Font]:
    """字体表, 每种字体通常自成一组, 老的文件也有连着写的"""

    fonts: dict[int, Font] = {}
    number, page, is_symbol = 0, default, False
    items = [item for child in group for item in (child if isinstance(child, Group) else [child])]
    for item in items:
        match item:
            case Word("f", n):
                number, page, is_symbol = n or 0, default, False
            case Word("fcharset", n):
                is_symbol = n == SYMBOL
                page = codec(CHARSETS[n]) if n in CHARSETS else default
            case Word("cpg", n) if n:
                page = codec(n)
            case bytes() if number not in fonts:
                fonts[number] = Font(item.decode(page, "replace").strip().rstrip(";"), page, is_symbol)
    return fonts
