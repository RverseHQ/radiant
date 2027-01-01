import re
from xml.etree.ElementTree import Element, SubElement

from radiant.html.css import Settings, Sheet, plain
from radiant.translation import add_level, add_list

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
        self.names: set[str] = set()
        """加过的 Word 的系列和列表"""

    def add_html(self, tag: str, format: str, start: str) -> str:
        """加一个 ol 或 ul, 返回列表的编号"""

        name = f"{tag} {len(self.root)}"
        details = {
            "start": start if start.isdecimal() and int(start) else "1",
            "numFmt": "bullet" if tag == "ul" else FORMATS.get(format, "decimal"),
            "lvlText": "%1.",
        }
        add_level(SubElement(self.root, "abstractNum", abstractNumId=name), 0, details)
        add_list(self.root, name, name)
        return name

    def find_word(self, place: str) -> tuple[str, str] | None:
        """Word 写在 mso-list 里的列表, 返回它的编号和第几级"""

        found = PLACE.match(place)
        if found is None:
            return None

        series, level, change = found.groups()
        name = f"{series} {change}"
        if name not in self.names:
            is_first = series not in self.names
            if is_first:
                parent = SubElement(self.root, "abstractNum", abstractNumId=series)
                for depth in DEPTHS:
                    add_level(parent, depth, read_level(self.settings(series, depth), depth))
            item = add_list(self.root, name, series)
            if not is_first:
                self.override(item, series, change)
            self.names |= {series, name}
        return name, str(int(level) - 1)

    def settings(self, series: str, depth: int, name: str = "") -> Settings:
        """一级编号的格式, name 是单独改过格式的列表"""

        return self.sheet.special.get(f"@list {series}:level{depth + 1} {name}".strip(), {})

    def override(self, item: Element, series: str, name: str) -> None:
        """引用同一个系列的第二个列表起, 各级都从头数。单独改过格式的和从 0 开始的反而接着数"""

        for depth in DEPTHS:
            own = self.settings(series, depth, name)
            level = SubElement(item, "lvlOverride", ilvl=str(depth))
            if "mso-level-text" in own:
                add_level(level, depth, read_level(own, depth))
            elif (first := start(own or self.settings(series, depth))) != "0":
                SubElement(level, "startOverride", val=first)


def read_level(settings: Settings, depth: int) -> dict[str, object]:
    """一级编号的格式"""

    format = settings.get("mso-level-number-format", "decimal")
    first, *rest = format.split("-")
    details: dict[str, object] = {
        "start": start(settings),
        "numFmt": FORMATS.get(format, first + "".join(map(str.capitalize, rest))),
        "lvlText": plain(settings.get("mso-level-text", f"%{depth + 1}.")),
        "suff": "nothing" if settings.get("mso-level-suffix") == "none" else "tab",
    }
    if settings.get("mso-level-legal-format") == "yes":
        details["isLgl"] = 1
    if settings.get("mso-level-numbering") == "continue":
        details["lvlRestart"] = 0
    elif "mso-level-reset-level" in settings:
        details["lvlRestart"] = int(settings["mso-level-reset-level"].removeprefix("level")) - 1  # Word 写的比 docx 里的多一
    return details


def start(settings: Settings) -> str:
    """从几开始。Word 有时写出没有意义的大数, 自己也不认"""

    n = settings.get("mso-level-start-at", "1")
    return n if len(n) <= len("32767") else "1"
