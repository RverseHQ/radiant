from radiant.markdown import IMAGE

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
    },
    "Wingdings 2": {"¢": "■", "£": "☐", "R": "☑", "Q": "☒", "S": "☒", "T": "☒", "P": "✓", "O": "✗"},
    "Webdings": {"a": "✓", "r": "✗", "c": "☐"},
    "WP TypographicSymbols": dict(zip("&'=>@ABC", "¶§’‘”“–—", strict=True)),
    "Symbol": {chr(code): shape for code, shape in zip(SYMBOL_CODES, SYMBOL_SHAPES, strict=True)},
}
"""符号字体把普通字符画成图形, 这里是常见的图形。最后一种是 WordPerfect 转来的文件里的标点"""


def symbol(font: str, code: int) -> str:
    """符号字体里的一个图形, 不常见的当图片。编码写成 00A8 和 F0A8 的都有"""

    return SYMBOLS.get(font, {}).get(chr(code & 0xFF), IMAGE)


def symbols(font: str, text: str) -> str:
    """把用符号字体写的字换成看上去的图形, 其他字体原样返回"""

    if font not in SYMBOLS:
        return text

    shown = ""
    for character in text:
        if "\uf021" <= character <= "\uf0ff":
            shown += symbol(font, ord(character))
        else:
            shown += SYMBOLS[font].get(character, character)
    return shown
