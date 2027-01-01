from xml.etree.ElementTree import Element, SubElement

from radiant.doc.binary import block, number
from radiant.doc.word97 import Word97

FORMATS = {
    1: "upperRoman",
    2: "lowerRoman",
    3: "upperLetter",
    4: "lowerLetter",
    5: "ordinal",
    11: "japaneseCounting",
    14: "decimalFullWidth",
    18: "decimalEnclosedCircle",
    22: "decimalZero",
    23: "bullet",
    26: "decimalEnclosedFullstop",
    27: "decimalEnclosedParen",
    28: "decimalEnclosedCircleChinese",
    29: "ideographEnclosedCircle",
    30: "ideographTraditional",
    37: "chineseCounting",
    38: "chineseLegalSimplified",
    39: "chineseCountingThousand",
    57: "numberInDash",
    255: "none",
}
"""编号格式, 没列的都当阿拉伯数字"""


NO_STYLE = 0xFFF
"""这一级没有指定的样式"""


def read_numbering(word: Word97) -> Element:
    """编号的系列, 和引用系列的列表"""

    root = Element("numbering")
    start, size = word.place("series")
    series, lists = word.table("series"), word.table("lists")
    levels = word.tables[start + size :]  # 各级的格式紧跟在系列后面, 不算在长度里
    at = 0
    for n in range(number(series[:2])):
        head = series[2 + n * 28 :][:28]
        item = SubElement(root, "abstractNum", abstractNumId=str(number(head[:4])))
        is_flat = head[26] & 1
        for depth in range(1 if is_flat else 9):
            at = add_level(item, levels, at, depth)
            owner = number(head[8 + depth * 2 :][:2])
            if owner != NO_STYLE:
                SubElement(item[-1], "pStyle", val=str(owner))

    count = number(lists[:4])
    at = 4 + count * 16
    for n in range(count):
        head = lists[4 + n * 16 :][:16]
        item = SubElement(root, "num", numId=str(n + 1))
        SubElement(item, "abstractNumId", val=str(number(head[:4])))
        at += 4
        for _ in range(head[12]):  # 单独改过的几级
            start, flags = lists[at : at + 4], lists[at + 4]
            depth = flags & 0xF
            override = SubElement(item, "lvlOverride", ilvl=str(depth))
            at += 8
            if flags & 0x20:
                at = add_level(override, lists, at, depth)
            if flags & 0x10:
                SubElement(override, "startOverride", val=str(number(start)))
    return root


def add_level(parent: Element, data: bytes, at: int, depth: int) -> int:
    """一级编号的格式, 返回下一级从哪里开始"""

    head = data[at : at + 28]
    at += 28 + head[24] + head[25]  # 跳过编号自己的字体和缩进
    text = block(data, at, unit=2)
    places = {*head[6:15]}  # 第几个字是哪一级的编号, 别的控制字符是多余的
    label = "".join(
        f"%{ord(character) + 1}" if n in places else character
        for n, character in enumerate(text.decode("utf-16-le", "replace"), 1)
        if n in places or character >= " "
    )
    level = SubElement(parent, "lvl", ilvl=str(depth))
    details = {
        "start": number(head[:4]),
        "numFmt": FORMATS.get(head[4], "decimal"),
        "lvlText": label,
        "suff": "nothing" if head[15] == 2 else "tab",
    }
    if head[5] & 4:
        details["isLgl"] = 1
    if head[5] & 8:
        details["lvlRestart"] = head[26]
    for name, value in details.items():
        SubElement(level, name, val=str(value))
    return at + 2 + len(text)
