import re
from xml.etree.ElementTree import Element, SubElement

from radiant.rtf.fonts import plain
from radiant.rtf.groups import Group, Word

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


def children(group: Group, name: str) -> list[Group]:
    """直接在里面的某一种组"""

    return [item for item in group if isinstance(item, Group) and item.name == name]


def numbers(group: Group) -> dict[str, int]:
    """直接在里面的控制字和参数"""

    return {item.name: item.number or 0 for item in group if isinstance(item, Word)}


def add_series(root: Element, table: Group, codec: str) -> None:
    """编号的系列"""

    for item in children(table, "list"):
        series = SubElement(root, "abstractNum", abstractNumId=str(numbers(item).get("listid", 0)))
        for depth, level in enumerate(children(item, "listlevel")):
            add_level(series, level, depth, codec)


def add_lists(root: Element, table: Group, codec: str) -> None:
    """引用系列的列表, 可以单独改掉几级"""

    for item in children(table, "listoverride"):
        about = numbers(item)
        element = SubElement(root, "num", numId=str(about.get("ls", 0)))
        SubElement(element, "abstractNumId", val=str(about.get("listid", 0)))
        for depth, change in enumerate(children(item, "lfolevel")):
            settings = numbers(change)
            override = SubElement(element, "lvlOverride", ilvl=str(depth))
            if "listoverridestartat" in settings and "levelstartat" in settings:
                SubElement(override, "startOverride", val=str(settings["levelstartat"]))
            for level in children(change, "listlevel"):
                add_level(override, level, depth, codec)


def add_level(parent: Element, group: Group, depth: int, codec: str) -> None:
    """一级编号的格式"""

    about = numbers(group)
    text = "".join(plain(item, codec) for item in children(group, "leveltext"))
    level = SubElement(parent, "lvl", ilvl=str(depth))
    details = {
        "start": about.get("levelstartat", 1),
        "numFmt": FORMATS.get(about.get("levelnfcn", about.get("levelnfc", 0)), "decimal"),
        # 第一个字是长度, 小于 9 的是第几级的编号
        "lvlText": re.sub("[\0-\x08]", lambda place: f"%{ord(place[0]) + 1}", text[1 : 1 + ord(text[0])] if text else ""),
        "suff": "nothing" if about.get("levelfollow") == 2 else "tab",
    }
    if about.get("levellegal"):
        details["isLgl"] = 1
    if about.get("levelnorestart"):
        details["lvlRestart"] = 0
    for name, value in details.items():
        SubElement(level, name, val=str(value))
