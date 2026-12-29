import re
from collections.abc import Callable
from xml.etree.ElementTree import Element

from ._xml import val

LISTED = {
    "decimalEnclosedCircle": "①②③④⑤⑥⑦⑧⑨⑩⑪⑫⑬⑭⑮⑯⑰⑱⑲⑳",
    "decimalEnclosedCircleChinese": "①②③④⑤⑥⑦⑧⑨⑩",
    "decimalEnclosedParen": "⑴⑵⑶⑷⑸⑹⑺⑻⑼⑽⑾⑿⒀⒁⒂⒃⒄⒅⒆⒇",
    "ideographTraditional": "甲乙丙丁戊己庚辛壬癸",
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


def roman(n: int) -> str:
    text = ""
    for value, letters in ROMAN.items():
        text += letters * (n // value)
        n %= value
    return text


def chinese(n: int, digits: str = "〇一二三四五六七八九", units: str = "千百十") -> str:
    zero = digits[0]
    text = "".join(digits[int(d)] + (unit if d != "0" else "") for d, unit in zip(f"{n:04}", [*units, ""], strict=True))
    text = re.sub(f"{zero}+", zero, text).strip(zero)
    return text.removeprefix("一") if 10 <= n < 20 else text


def number(n: int, fmt: str | None) -> str:
    """按编号格式写出数字, 不常见的格式写成阿拉伯数字"""

    match fmt:
        case "none":
            return ""
        case "upperRoman":
            return roman(n)
        case "lowerRoman":
            return roman(n).lower()
        case "upperLetter" | "lowerLetter":
            # Z 之后是 AA、BB, 不是 AA、AB
            letters = chr(ord("A") + (n - 1) % 26) * ((n - 1) // 26 + 1)
            return letters if fmt == "upperLetter" else letters.lower()
        case "chineseCounting" | "chineseCountingThousand" | "japaneseCounting":
            return chinese(n)
        case "chineseLegalSimplified":
            return chinese(n, "零壹贰叁肆伍陆柒捌玖", "仟佰拾")
        case _ if fmt in LISTED and 1 <= n <= len(LISTED[fmt]):
            return LISTED[fmt][n - 1]
    return str(n)


class Numbering:
    """自动编号。几个列表可以引用同一个系列, 这时接着数"""

    def __init__(self, root: Element, style_prop: Callable[[str | None, str], Element | None]) -> None:
        self.style_prop = style_prop
        self.lists = {num.get("numId"): num for num in root.findall("num")}
        self.series = {series.get("abstractNumId"): series for series in root.findall("abstractNum")}
        self.counts: dict[str | None, dict[int, int]] = {}
        self.used: set[str | None] = set()

    def level(self, list_id: str | None, depth: int) -> Element | None:
        """某一级的编号格式, 列表可以单独改掉系列里的"""

        override = self.lists[list_id].find(f"lvlOverride[@ilvl='{depth}']/lvl")
        if override is not None:
            return override
        series = self.series[val(self.lists[list_id], "abstractNumId")]
        linked = val(series, "numStyleLink")
        if linked:
            return self.level(val(self.style_prop(linked, "pPr/numPr/numId")), depth)
        return series.find(f"lvl[@ilvl='{depth}']")

    def start(self, list_id: str | None, depth: int) -> int:
        override = val(self.lists[list_id], f"lvlOverride[@ilvl='{depth}']/startOverride")
        return int(override or val(self.level(list_id, depth), "start") or 0)

    def next(self, list_id: str | None, depth: int) -> str:
        """下一个编号, 带上它和正文之间的空格"""

        if list_id not in self.lists or (level := self.level(list_id, depth)) is None:
            return ""

        counts = self.counts.setdefault(val(self.lists[list_id], "abstractNumId"), {})
        if list_id not in self.used:
            self.used.add(list_id)
            for override in self.lists[list_id].findall("lvlOverride[startOverride]"):
                counts.pop(int(override.get("ilvl", 0)), None)

        counts[depth] = counts[depth] + 1 if depth in counts else self.start(list_id, depth)
        for deeper in [d for d in counts if d > depth]:
            if depth < int(val(self.level(list_id, deeper), "lvlRestart") or deeper):
                del counts[deeper]

        if val(level, "numFmt") == "bullet":
            return "- "

        def fill(match: re.Match[str]) -> str:
            d = int(match[1]) - 1
            fmt = "decimal" if level.find("isLgl") is not None else val(self.level(list_id, d), "numFmt")
            return number(counts.setdefault(d, self.start(list_id, d)), fmt)

        text = re.sub("%([1-9])", fill, val(level, "lvlText") or "")
        return text + " " if text and val(level, "suff") != "nothing" else text
