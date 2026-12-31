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
    "decimalEnclosedFullstop": "⒈⒉⒊⒋⒌⒍⒎⒏⒐⒑⒒⒓⒔⒕⒖⒗⒘⒙⒚⒛",
    "ideographEnclosedCircle": "㈠㈡㈢㈣㈤㈥㈦㈧㈨㈩",
    "decimalEnclosedParen": "⑴⑵⑶⑷⑸⑹⑺⑻⑼⑽⑾⑿⒀⒁⒂⒃⒄⒅⒆⒇",
    "ideographTraditional": "甲乙丙丁戊己庚辛壬癸",
}
"""逐个列举的编号, 用完后 Word 改用阿拉伯数字"""

FULL_WIDTH = str.maketrans("0123456789", "０１２３４５６７８９")
CHINESE = str.maketrans("0123456789", "○一二三四五六七八九")


def numeral(n: int, format: str | None) -> str:
    """按 Word 的编号格式写出数字, 不常见的格式写成阿拉伯数字"""

    match format:
        case "none" | "bullet":  # “%1.%2”里引用的那一级是项目符号, 就空着
            return ""
        case "upperRoman":
            return roman(n)
        case "lowerRoman":
            return roman(n).lower()
        case "upperLetter":
            return _letters(n)
        case "lowerLetter":
            return _letters(n).lower()
        case "decimalZero":
            return f"{n:02}"
        case "ordinal":
            return f"{n}{_ordinal_suffix(n)}"
        case "decimalFullWidth":
            return str(n).translate(FULL_WIDTH)
        case "numberInDash":
            return f"- {n} -"
        case "chineseCounting" if n >= 100:  # 一百以上只逐位念
            return str(n).translate(CHINESE)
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


def _ordinal_suffix(n: int) -> str:
    """英文序数的词尾, 11 到 13 都是 th"""

    if n % 100 in (11, 12, 13):
        return "th"
    return {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")


def _letters(n: int) -> str:
    """Z 之后是 AA、BB, 不是 AA、AB"""

    repeat, position = divmod(n - 1, 26)
    return "ABCDEFGHIJKLMNOPQRSTUVWXYZ"[position] * (repeat + 1)


def _chinese(n: int, digits: str, units: str) -> str:
    """中文数字, 连着的几个零只读一个, 十几读作“十几”而不是“一十几”"""

    if n > 9999:
        return str(n)

    zero = digits[0]
    text = ""
    for digit, unit in zip(f"{n:04}", [*units, ""], strict=True):
        text += zero if digit == "0" else digits[int(digit)] + unit
    text = re.sub(f"{zero}+", zero, text).strip(zero)
    return text.removeprefix("一") if 10 <= n < 20 else text
