import codecs
import re

BOMS = {codecs.BOM_UTF8: "utf-8", codecs.BOM_UTF16_LE: "utf-16-le", codecs.BOM_UTF16_BE: "utf-16-be"}
"""开头的记号说明了编码"""

META = re.compile(rb"""<meta\b[^>]*?charset\s*=\s*["']?\s*([\w-]+)""", re.IGNORECASE)

CHINESE = {"gb2312", "gbk", "x-gbk", "cp936", "gb_2312-80", "x-cp20936"}
"""这几个名字说的都是中文 Windows 的编码, 实际的字常常比名字说的多"""


def decode(data: bytes, charset: str = "") -> str:
    """把网页的字节变成字, charset 是网页外面声明的编码"""

    for bom, name in BOMS.items():
        if data.startswith(bom):
            return data[len(bom) :].decode(name, "replace")

    meta = META.search(data)
    for name in (meta[1].decode() if meta else "", charset):  # 两处不一样时 Word 听网页自己的
        try:
            codecs.lookup(name)
        except LookupError:
            continue
        return data.decode("gb18030" if name.lower() in CHINESE else name, "replace")

    # 没有声明时 Word 总当成系统的编码, 于是 UTF-8 的全是乱码。GBK 的文字碰巧又是合法的 UTF-8 几乎不可能, 所以分得开
    try:
        return data.decode()
    except UnicodeDecodeError:
        return data.decode("gb18030", "replace")
