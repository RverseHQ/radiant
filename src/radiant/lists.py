from collections.abc import Container, Mapping
from xml.etree.ElementTree import Element, SubElement


def add_list(numbering: Element, name: str, series: str) -> Element:
    """加一个引用某个系列的列表"""

    element = SubElement(numbering, "num", numId=name)
    SubElement(element, "abstractNumId", val=series)
    return element


def add_level(parent: Element, depth: int, details: Mapping[str, object]) -> None:
    """给系列或列表加上一级编号的格式, 空的就是没有规定"""

    level = SubElement(parent, "lvl", ilvl=str(depth))
    for name, value in details.items():
        if value is not None:
            SubElement(level, name, val=str(value))


def read_label(text: str, places: Container[int]) -> str:
    """编号的样子。places 里的几个字写的是第几级, 换成 %1 这样, 别的控制字符是多余的"""

    return "".join(
        f"%{ord(character) + 1}" if n in places else character
        for n, character in enumerate(text, 1)
        if n in places or character >= " "
    )
