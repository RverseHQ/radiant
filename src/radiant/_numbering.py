import re
from collections.abc import Callable
from xml.etree.ElementTree import Element

from ._xml import val

HAN_UNITS = "万千百十", "一二三四五六七八九"
"""小写中文数字的单位和数字"""

LEGAL_UNITS = "萬仟佰拾", "壹贰叁肆伍陆柒捌玖"
"""大写中文数字的单位和数字"""

ENCLOSED = {
    "decimalEnclosedCircle": "①②③④⑤⑥⑦⑧⑨⑩⑪⑫⑬⑭⑮⑯⑰⑱⑲⑳",
    "decimalEnclosedCircleChinese": "①②③④⑤⑥⑦⑧⑨⑩",
    "decimalEnclosedParen": "⑴⑵⑶⑷⑸⑹⑺⑻⑼⑽⑾⑿⒀⒁⒂⒃⒄⒅⒆⒇",
    "decimalEnclosedFullstop": "⒈⒉⒊⒋⒌⒍⒎⒏⒐⒑⒒⒓⒔⒕⒖⒗⒘⒙⒚⒛",
    "ideographEnclosedCircle": "㈠㈡㈢㈣㈤㈥㈦㈧㈨㈩",
    "ideographTraditional": "甲乙丙丁戊己庚辛壬癸",
    "ideographZodiac": "子丑寅卯辰巳午未申酉戍亥",
}
"""逐个列举的编号, 用完后 Word 改用阿拉伯数字"""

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


def _roman(n: int) -> str:
    text = ""
    for value, letters in ROMAN.items():
        text += letters * (n // value)
        n %= value
    return text


def _letters(n: int) -> str:
    """Word 的 Z 之后是 AA、BB, 不是 AA、AB"""

    return chr(ord("A") + (n - 1) % 26) * ((n - 1) // 26 + 1)


def _digits(n: int, zero: str) -> str:
    return str(n).translate(str.maketrans("0123456789", zero + HAN_UNITS[1]))


def _han(n: int, zero: str, units: str, digits: str) -> str:
    text = "".join(digits[int(d) - 1] + unit if d != "0" else zero for d, unit in zip(f"{n:05}", [*units, ""], strict=True))
    return re.sub(f"{zero}+", zero, text).strip(zero) if zero else text


def _short_ten(n: int, text: str) -> str:
    return text.removeprefix("一") if 10 <= n < 20 else text


def number(n: int, fmt: str) -> str:
    """按 Word 的编号格式写出数字, 不认识的格式写成阿拉伯数字"""

    if fmt in ENCLOSED:
        return ENCLOSED[fmt][n - 1] if 1 <= n <= len(ENCLOSED[fmt]) else str(n)
    match fmt:
        case "none":
            return ""
        case "decimalZero":
            return f"{n:02}"
        case "upperRoman":
            return _roman(n)
        case "lowerRoman":
            return _roman(n).lower()
        case "upperLetter":
            return _letters(n)
        case "lowerLetter":
            return _letters(n).lower()
        case "chineseCountingThousand":
            return _short_ten(n, _han(n, "〇", *HAN_UNITS))
        case "chineseCounting" | "taiwaneseCounting":
            return _short_ten(n, _han(n, "", *HAN_UNITS)) if n < 100 else _digits(n, "○")
        case "japaneseCounting":
            return re.sub("一([十百千])", r"\1", _han(n, "", *HAN_UNITS))
        case "chineseLegalSimplified":
            return _han(n, "零", *LEGAL_UNITS)
        case "ideographDigital":
            return _digits(n, "〇")
        case "decimalFullWidth" | "decimalFullWidth2":
            return str(n).translate({ord("0") + i: ord("０") + i for i in range(10)})
        case "numberInDash":
            return f"- {n} -"
    return str(n)


class Numbering:
    """给每个编号系列计数"""

    def __init__(self, root: Element, style_value: Callable[[str | None, str], str | None]) -> None:
        self.style_value = style_value
        self.nums = {num.get("numId"): num for num in root.findall("num")}
        self.series = {series.get("abstractNumId"): series for series in root.findall("abstractNum")}
        self.counts: dict[str | None, dict[int, int]] = {}
        self.used: set[str | None] = set()

    def level(self, num_id: str | None, ilvl: int) -> Element | None:
        """某一级的编号格式"""

        num = self.nums[num_id]
        override = num.find(f"lvlOverride[@ilvl='{ilvl}']/lvl")
        if override is not None:
            return override
        series = self.series.get(val(num, "abstractNumId"))
        linked = val(series, "numStyleLink")
        if linked:
            return self.level(self.style_value(linked, "pPr/numPr/numId"), ilvl)
        return None if series is None else series.find(f"lvl[@ilvl='{ilvl}']")

    def start(self, num_id: str | None, ilvl: int) -> int:
        override = val(self.nums[num_id], f"lvlOverride[@ilvl='{ilvl}']/startOverride")
        return int(override or val(self.level(num_id, ilvl), "start") or 0)

    def next(self, num_id: str | None, ilvl: int) -> str:
        """下一个编号, 带上它和正文之间的空格"""

        if num_id not in self.nums or (level := self.level(num_id, ilvl)) is None:
            return ""

        # 引用同一系列的列表接着数, 除非这个列表第一次出现时要求重新开始
        num = self.nums[num_id]
        counts = self.counts.setdefault(val(num, "abstractNumId"), {})
        if num_id not in self.used:
            self.used.add(num_id)
            for override in num.findall("lvlOverride"):
                if override.find("startOverride") is not None:
                    counts.pop(int(override.get("ilvl", 0)), None)

        counts[ilvl] = counts[ilvl] + 1 if ilvl in counts else self.start(num_id, ilvl)
        for deeper in [k for k in counts if k > ilvl]:
            if ilvl < int(val(self.level(num_id, deeper), "lvlRestart") or deeper):
                del counts[deeper]

        if val(level, "numFmt") == "bullet":
            return "- "

        def fill(match: re.Match[str]) -> str:
            k = int(match[1]) - 1
            fmt = None if level.find("isLgl") is not None else val(self.level(num_id, k), "numFmt")
            return number(counts.setdefault(k, self.start(num_id, k)), fmt or "decimal")

        text = re.sub("%([1-9])", fill, val(level, "lvlText") or "")
        return text + " " if text and val(level, "suff") != "nothing" else text
