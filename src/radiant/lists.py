from collections.abc import Mapping
from xml.etree.ElementTree import Element, SubElement


def add_list(numbering: Element, name: str, series: str) -> Element:
    """加一个引用某个系列的列表"""

    element = SubElement(numbering, "num", numId=name)
    SubElement(element, "abstractNumId", val=series)
    return element


def add_level(parent: Element, depth: int, details: Mapping[str, object]) -> None:
    """给系列或列表加上一级编号的格式"""

    level = SubElement(parent, "lvl", ilvl=str(depth))
    for name, value in details.items():
        SubElement(level, name, val=str(value))
