import re

from radiant.markdown import IMAGE

PRIVATE = re.compile("[\ue000-\uf8ff]")
"""私用区的字, 标准没有规定是什么"""

GBK_RARE = bytes([*range(0x50, 0x7F), *range(0x80, 0xA1)])
"""GBK 最后收的一批生僻字的后一个字节, 前一个都是 FE"""

STANDARD = {chr(0xE815 + n): bytes([0xFE, byte]).decode("gb18030") for n, byte in enumerate(GBK_RARE)} | {"\ue5e5": "\u3000"}
"""Windows 从前没有对应的 Unicode, 先放在私用区的字: 人名里的“䶮”之类, 和另一个全角空格"""

SYMBOL_CODES = [*range(0x21, 0x7F), *range(0xA1, 0xF0), *range(0xF1, 0xFF)]
SYMBOL_SHAPES = (
    "!∀#∃%&∋()∗+,−./0123456789:;<=>?≅ΑΒΧΔΕΦΓΗΙϑΚΛΜΝΟΠΘΡΣΤΥςΩΞΨΖ[∴]⊥_‾αβχδεφγηιϕκλμνοπθρστυϖωξψζ{|}∼"
    "ϒ′≤⁄∞ƒ♣♦♥♠↔←↑→↓°±″≥×∝∂•÷≠≡≈…|—↵ℵℑℜ℘⊗⊕∅∩∪⊃⊇⊄⊂⊆∈∉∠∇®©™∏√⋅¬∧∨⇔⇐⇑⇒⇓◊〈®©™∑⎛⎜⎝⎡⎢⎣⎧⎨⎩⎪"
    "〉∫⌠⎮⌡⎞⎟⎠⎤⎥⎦⎫⎬⎭"
)
"""Symbol 字体把希腊字母和数学符号放在普通字符的位置上, 这是它完整的编码"""

SYMBOLS = {
    "Wingdings": {
        "¨": "☐",
        "o": "☐",
        "þ": "☑",
        "ý": "☒",
        "x": "☒",
        "ü": "✓",
        "û": "✗",
        "l": "●",
        "n": "■",
        "u": "◆",
        "à": "→",
        "Ø": "➢",
        "v": "❖",
        "§": "▪",
        "\x9f": "•",
        "p": "□",
        "J": "☺",
        "L": "☹",
        "(": "☎",
        **dict(zip(map(chr, range(0x80, 0x96)), "⓪①②③④⑤⑥⑦⑧⑨⑩⓿❶❷❸❹❺❻❼❽❾❿", strict=True)),
    },
    "Wingdings 2": {"¢": "■", "£": "☐", "R": "☑", "Q": "☒", "S": "☒", "T": "☒", "P": "✓", "O": "✗"},
    "Webdings": {"a": "✓", "r": "✗", "c": "☐"},
    "WP TypographicSymbols": dict(zip("&'=>@ABC", "¶§’‘”“–—", strict=True)),
    "Symbol": {chr(code): shape for code, shape in zip(SYMBOL_CODES, SYMBOL_SHAPES, strict=True)},
}
"""符号字体把普通字符画成图形, 这里是常见的图形。最后一种是 WordPerfect 转来的文件里的标点"""


def symbol(font: str, code: int) -> str:
    """符号字体里的一个图形, 不常见的当图片。编码写成 00A8 和 F0A8 的都有"""

    character = chr(code & 0xFF)
    return " " if character == " " else SYMBOLS.get(font, {}).get(character, IMAGE)


def symbols(font: str, text: str) -> str:
    """把用符号字体写的字换成看上去的图形, 其他字体原样返回"""

    if font not in SYMBOLS:
        return text

    shown = ""
    for character in text:
        if "\uf020" <= character <= "\uf0ff":
            shown += symbol(font, ord(character))
        else:
            shown += SYMBOLS[font].get(character, character)
    return shown


def standard(text: str) -> str:
    """私用区的字换成标准的, 不知道是什么的在屏幕上是空白, 去掉"""

    return PRIVATE.sub(lambda private: STANDARD.get(private[0], ""), text)
