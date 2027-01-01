import re

WESTERN = "cp1252"
"""西文的编码"""

CHINESE = "gb18030"
"""中文的编码, 国标和 GBK 都包括在里面"""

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

PAIRED = re.compile(rb"(?:[\x00-\x7f]++|[\xa1-\xf7][\xa1-\xfe])*+")
"""不是英文就是两两成对的国标汉字"""


def guess(data: bytes, otherwise: str) -> str:
    """没说明编码的字是什么编码。中文碰巧又是合法的 UTF-8 几乎不可能, 所以先试 UTF-8, 都对不上才是 otherwise"""

    try:
        data.decode()
    except UnicodeDecodeError:
        return CHINESE if PAIRED.fullmatch(data) else otherwise
    return "utf-8"
