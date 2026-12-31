from collections.abc import Mapping
from xml.etree.ElementTree import Element, SubElement

from radiant.rtf.groups import Group, children, numbers, plain

FORMATS = {
    1: "upperRoman",
    2: "lowerRoman",
    3: "upperLetter",
    4: "lowerLetter",
    11: "japaneseCounting",
    18: "decimalEnclosedCircle",
    23: "bullet",
    27: "decimalEnclosedParen",
    28: "decimalEnclosedCircleChinese",
    30: "ideographTraditional",
    37: "chineseCounting",
    38: "chineseLegalSimplified",
    39: "chineseCountingThousand",
    255: "none",
}
"""编号格式, 没列的都当阿拉伯数字"""

OLD_FORMATS = {
    "pnlvlblt": "bullet",
    "pnucrm": "upperRoman",
    "pnlcrm": "lowerRoman",
    "pnucltr": "upperLetter",
    "pnlcltr": "lowerLetter",
    "pndbnum": "chineseCounting",
    "pndbnuml": "chineseLegalSimplified",
    "pncnum": "decimalEnclosedCircle",
    "pnzodiac": "ideographTraditional",
    "pngbnum": "ideographTraditional",
}
"""老式编号的格式"""


class Numbering:
    """编号的两种写法, 都写成 docx 的系列和列表"""

    def __init__(self) -> None:
        self.root = Element("numbering")
        self.old: tuple[tuple[str, str, str], str] | None = None
        """上一段老式编号的样子和列表, 样子没变就接着数"""

    def add_series(self, table: Group, codec: str) -> None:
        """编号的系列"""

        for item in children(table, "list"):
            series = SubElement(self.root, "abstractNum", abstractNumId=str(numbers(item).get("listid", 0)))
            for depth, level in enumerate(children(item, "listlevel")):
                add_level(series, depth, read_level(level, codec))

    def add_lists(self, table: Group, codec: str) -> None:
        """引用系列的列表, 可以单独改掉几级"""

        series = {item.get("abstractNumId") for item in self.root}
        for item in children(table, "listoverride"):
            about = numbers(item)
            if str(about.get("listid")) not in series:
                continue

            element = self.add_list(str(about.get("ls", 0)), str(about.get("listid", 0)))
            for depth, change in enumerate(children(item, "lfolevel")):
                levels = children(change, "listlevel")
                override = SubElement(element, "lvlOverride", ilvl=str(depth))
                for level in levels:
                    add_level(override, depth, read_level(level, codec))
                if "listoverridestartat" in numbers(change):  # 格式也换了的话, 从几开始写在新格式里
                    starts = [numbers(place).get("levelstartat") for place in (change, *levels)]
                    SubElement(override, "startOverride", val=str(next(filter(None, starts), 0)))

    def add_list(self, name: str, series: str) -> Element:
        """一个列表"""

        element = SubElement(self.root, "num", numId=name)
        SubElement(element, "abstractNumId", val=series)
        return element

    def old_list(self, group: Group, codec: str) -> str:
        """老式编号没有列表, 每段都写着自己的格式。返回这一段算在哪个列表里, 不显示编号的是空的"""

        about = numbers(group)
        if "pnlvlcont" in about:
            return ""

        before, after = ("".join(plain(item, codec) for item in children(group, name)) for name in ("pntxtb", "pntxta"))
        format = next((format for word, format in OLD_FORMATS.items() if word in about), "decimal")
        look = format, before, after
        if self.old and self.old[0] == look:
            return self.old[1]

        name = f"old {len(self.root)}"
        self.add_list(name, name)
        series = SubElement(self.root, "abstractNum", abstractNumId=name)
        add_level(series, 0, {"start": about.get("pnstart", 0), "numFmt": format, "lvlText": f"{before}%1{after}"})
        if format != "bullet":  # 中间夹着项目符号不影响数数
            self.old = look, name
        return name


def add_level(parent: Element, depth: int, details: Mapping[str, object]) -> None:
    """一级编号的格式"""

    level = SubElement(parent, "lvl", ilvl=str(depth))
    for name, value in details.items():
        SubElement(level, name, val=str(value))


def read_level(group: Group, codec: str) -> dict[str, object]:
    """一级编号的格式"""

    about = numbers(group)
    text, places = ("".join(plain(item, codec) for item in children(group, name)) for name in ("leveltext", "levelnumbers"))
    size, text = text[:1], text[1:]
    details = {
        "start": about.get("levelstartat", 0),
        "numFmt": FORMATS.get(about.get("levelnfcn", about.get("levelnfc", 0)), "decimal"),
        # places 列着第几个字是编号, 那里写的是第几级
        "lvlText": "".join(
            f"%{ord(character) + 1}" if chr(n) in places else character
            for n, character in enumerate(text[: ord(size or "\0")], 1)
            if chr(n) in places or character >= " "
        ),
        "suff": "nothing" if about.get("levelfollow") == 2 else "tab",
    }
    if about.get("levellegal"):
        details["isLgl"] = 1
    if about.get("levelnorestart"):
        details["lvlRestart"] = 0
    return details
