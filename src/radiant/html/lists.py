import re
from xml.etree.ElementTree import Element, SubElement

from radiant.html.css import Settings, Sheet, plain

FORMATS = {
    "a": "lowerLetter",
    "A": "upperLetter",
    "i": "lowerRoman",
    "I": "upperRoman",
    "lower-alpha": "lowerLetter",
    "upper-alpha": "upperLetter",
    "lower-roman": "lowerRoman",
    "upper-roman": "upperRoman",
    "alpha-lower": "lowerLetter",
    "alpha-upper": "upperLetter",
    "roman-lower": "lowerRoman",
    "roman-upper": "upperRoman",
    "arabic-leading-zero": "decimalZero",
    "num-in-dash": "numberInDash",
}
"""网页的编号格式, 和 Word 写在网页里的格式中与 docx 名字不同的几种"""

PLACE = re.compile(r"(l\d+) level(\d) (lfo\d+)")
"""段落用哪个系列的哪一级, 属于哪个列表"""

DEPTHS = range(9)


class Lists:
    """一边读一边加的列表, 最后就是 docx 的编号部件"""

    def __init__(self, sheet: Sheet) -> None:
        self.sheet = sheet
        self.root = Element("numbering")
        self.names: dict[tuple[str, str], str] = {}
        """Word 的列表 -> 编号"""

    def add_html(self, tag: str, format: str, start: str) -> str:
        """加一个 ol 或 ul, 返回列表的编号"""

        series = str(len(self.root))
        level = SubElement(SubElement(self.root, "abstractNum", abstractNumId=series), "lvl", ilvl="0")
        SubElement(level, "numFmt", val="bullet" if tag == "ul" else FORMATS.get(format, "decimal"))
        SubElement(level, "lvlText", val="%1.")
        SubElement(level, "start", val=start if start.isdecimal() and int(start) else "1")
        return self.add(series)

    def add(self, series: str, start: str = "") -> str:
        """加一个引用某个系列的列表, 可以指定重新从几开始"""

        name = str(len(self.root))
        item = SubElement(self.root, "num", numId=name)
        SubElement(item, "abstractNumId", val=series)
        if start:
            SubElement(SubElement(item, "lvlOverride", ilvl="0"), "startOverride", val=start)
        return name

    def restart(self, name: str, start: str) -> str:
        """同一个列表从另一个数接着数"""

        return self.add(self.root[int(name)][0].attrib["val"], start)

    def find_word(self, place: str) -> tuple[str, str] | None:
        """Word 写在 mso-list 里的列表, 返回它的编号和第几级"""

        found = PLACE.match(place)
        if found is None:
            return None

        series, depth, name = found.groups()
        if (series, name) not in self.names:
            is_first = (series, "") not in self.names
            if is_first:
                self.names[series, ""] = str(len(self.root))
                parent = SubElement(self.root, "abstractNum", abstractNumId=self.names[series, ""])
                for level in DEPTHS:
                    add_level(parent, self.settings(series, level), level)
            self.names[series, name] = self.add(self.names[series, ""])
            if not is_first:
                self.override(self.root[-1], series, name)
        return self.names[series, name], str(int(depth) - 1)

    def settings(self, series: str, depth: int, name: str = "") -> Settings:
        """一级编号的格式, name 是单独改过格式的列表"""

        return self.sheet.special.get(f"@list {series}:level{depth + 1} {name}".strip(), {})

    def override(self, item: Element, series: str, name: str) -> None:
        """引用同一个系列的第二个列表起, 各级都从头数。单独改过格式的和从 0 开始的反而接着数"""

        for depth in DEPTHS:
            own = self.settings(series, depth, name)
            level = SubElement(item, "lvlOverride", ilvl=str(depth))
            if "mso-level-text" in own:
                add_level(level, own, depth)
            elif (first := start(own or self.settings(series, depth))) != "0":
                SubElement(level, "startOverride", val=first)


def add_level(parent: Element, settings: Settings, depth: int) -> None:
    """一级编号的格式"""

    level = SubElement(parent, "lvl", ilvl=str(depth))
    format = settings.get("mso-level-number-format", "decimal")
    first, *rest = format.split("-")
    SubElement(level, "numFmt", val=FORMATS.get(format, first + "".join(map(str.capitalize, rest))))
    SubElement(level, "lvlText", val=plain(settings.get("mso-level-text", f"%{depth + 1}.")))
    SubElement(level, "start", val=start(settings))
    SubElement(level, "suff", val="nothing" if settings.get("mso-level-suffix") == "none" else "tab")
    if settings.get("mso-level-legal-format") == "yes":
        SubElement(level, "isLgl")
    if settings.get("mso-level-numbering") == "continue":
        SubElement(level, "lvlRestart", val="0")
    elif "mso-level-reset-level" in settings:
        after = int(settings["mso-level-reset-level"].removeprefix("level")) - 1  # Word 写的比 docx 里的多一
        SubElement(level, "lvlRestart", val=str(after))


def start(settings: Settings) -> str:
    """从几开始。Word 有时写出没有意义的大数, 自己也不认"""

    n = settings.get("mso-level-start-at", "1")
    return n if len(n) <= len("32767") else "1"
