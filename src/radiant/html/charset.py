import codecs
import re
from contextlib import suppress

from radiant.charsets import CHINESE, guess

BOMS = {codecs.BOM_UTF8: "utf-8", codecs.BOM_UTF16_LE: "utf-16-le", codecs.BOM_UTF16_BE: "utf-16-be"}
"""开头的记号说明了编码"""

META = re.compile(rb"""<meta\b[^<>]*?charset\s*=\s*["']?\s*([\w-]+)""", re.IGNORECASE)

CHINESE_NAMES = {"gb2312", "gbk", "x-gbk", "cp936", "gb_2312-80", "x-cp20936"}
"""这几个名字说的都是中文 Windows 的编码, 实际的字常常比名字说的多"""


def decode(data: bytes) -> str:
    """把网页的字节变成字"""

    for bom, name in BOMS.items():
        if data.startswith(bom):
            return data[len(bom) :].decode(name, "replace")

    if meta := META.search(data):
        name = meta[1].decode().lower()
        with suppress(LookupError):
            return data.decode(CHINESE if name in CHINESE_NAMES else name, "replace")

    return data.decode(guess(data, CHINESE), "replace")  # Word 总当成系统的编码, 于是 UTF-8 的全是乱码
