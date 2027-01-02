import re
from functools import cache
from unicodedata import category, normalize

from radiant.symbols import STANDARD, SYMBOLS, symbol

SUBSET = re.compile(r"^[A-Z]{6}\+")
"""字体名前面的编号, 表示只嵌入了用到的字"""

ANONYMOUS = b"CIDFont+"
"""Windows 自带的 PDF 打印机把字体都改名叫 CIDFont+F1 这样, 真名只在嵌入的字体里"""

SYMBOL_FONTS = {"Wingdings-Regular": "Wingdings", "Wingdings2": "Wingdings 2", "SymbolMT": "Symbol"}
"""符号字体在 PDF 里的名字 -> 在 Word 里的名字"""

RADICALS = str.maketrans("⺠⻄⻅⻆⻉⻋⻓⻔⻘⻚⻛⻜⻝⻢⻣⻥⻦⻨⻩⻬⻮⻰", "民西见角贝车长门青页风飞食马骨鱼鸟麦黄齐齿龙")
"""有的字体把字写成长得一样的部首, 这些是 Unicode 没有规定对应关系的"""

UNKNOWN = "\ufffd"
"""字体没有说明是什么的字"""


@cache
def character(code: int, font: str) -> str:
    """一个字看上去是什么"""

    text = chr(code)
    if code == 2:  # pdfium 用它表示行末的连字符
        return "-"
    if "\u2e80" <= text <= "\u2fdf":
        return normalize("NFKC", text).translate(RADICALS)
    font = SYMBOL_FONTS.get(font, font)
    # 符号字体的字有的写成普通字母, Symbol 里别的字已经是对的
    if (font in SYMBOLS or font.startswith("Wingdings")) and (
        text.isascii() and text.isalpha() or font != "Symbol" and code < 0x100 and not text.isspace()
    ):
        return symbol(font, code)
    if category(text) == "Co":
        return STANDARD.get(text) or symbol(font, code)
    return UNKNOWN if category(text) in ("Cc", "Cn") and not text.isspace() else text


def font_name(name: bytes) -> str:
    """去掉前面的编号。该用 UTF-8, 但不少中文软件直接写 GBK"""

    try:
        return SUBSET.sub("", name.decode())
    except UnicodeDecodeError:
        return SUBSET.sub("", name.decode("gb18030", "replace"))


def is_wide(text: str) -> bool:
    """中文和全角标点"""

    return "\u2e80" <= text <= "\uffef"
