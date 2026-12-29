from radiant.markdown import IMAGE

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
    },
    "Wingdings 2": {"£": "☐", "R": "☑", "Q": "☒", "S": "☒", "T": "☒", "P": "✓", "O": "✗"},
    "Symbol": {"£": "≤", "³": "≥", "±": "±", "´": "×", "¸": "÷", "¹": "≠", "»": "≈", "°": "°", "·": "•"},
}
"""符号字体把普通字符画成图形, 这里是常见的图形"""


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
