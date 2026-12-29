import re

ROMAN = {
    1000: "M",
    900: "CM",
    500: "D",
    400: "CD",
    100: "C",
    90: "XC",
    50: "L",
    40: "XL",
    10: "X",
    9: "IX",
    5: "V",
    4: "IV",
    1: "I",
}
"""罗马数字"""

LISTED = {
    "decimalEnclosedCircle": "①②③④⑤⑥⑦⑧⑨⑩⑪⑫⑬⑭⑮⑯⑰⑱⑲⑳",
    "decimalEnclosedCircleChinese": "①②③④⑤⑥⑦⑧⑨⑩",
    "decimalEnclosedParen": "⑴⑵⑶⑷⑸⑹⑺⑻⑼⑽⑾⑿⒀⒁⒂⒃⒄⒅⒆⒇",
    "ideographTraditional": "甲乙丙丁戊己庚辛壬癸",
}
"""逐个列举的编号, 用完后 Word 改用阿拉伯数字"""


def numeral(n: int, format: str | None) -> str:
    """按 Word 的编号格式写出数字, 不常见的格式写成阿拉伯数字"""

    match format:
        case "none":
            return ""
        case "upperRoman":
            return roman(n)
        case "lowerRoman":
            return roman(n).lower()
        case "upperLetter":
            return _letters(n)
        case "lowerLetter":
            return _letters(n).lower()
        case "chineseCounting" | "chineseCountingThousand" | "japaneseCounting":
            return _chinese(n, "〇一二三四五六七八九", "千百十")
        case "chineseLegalSimplified":
            return _chinese(n, "零壹贰叁肆伍陆柒捌玖", "仟佰拾")
        case _ if format in LISTED and 1 <= n <= len(LISTED[format]):
            return LISTED[format][n - 1]
    return str(n)


def roman(n: int) -> str:
    """大写罗马数字"""

    text = ""
    for amount, letters in ROMAN.items():
        text += letters * (n // amount)
        n %= amount
    return text


def _letters(n: int) -> str:
    """Z 之后是 AA、BB, 不是 AA、AB"""

    repeat, position = divmod(n - 1, 26)
    return "ABCDEFGHIJKLMNOPQRSTUVWXYZ"[position] * (repeat + 1)


def _chinese(n: int, digits: str, units: str) -> str:
    """中文数字, 连着的几个零只读一个, 十几读作“十几”而不是“一十几”"""

    zero = digits[0]
    text = ""
    for digit, unit in zip(f"{n:04}", [*units, ""], strict=True):
        text += zero if digit == "0" else digits[int(digit)] + unit
    text = re.sub(f"{zero}+", zero, text).strip(zero)
    return text.removeprefix("一") if 10 <= n < 20 else text
