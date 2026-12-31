from collections.abc import Mapping
from xml.etree.ElementTree import Element, SubElement


def marks(kind: str, look: Mapping[str, str]) -> tuple[str, str, str]:
    """公式里写在设置里的括号或求和号: 开头, 各部分之间, 结尾"""

    if kind == "nary":
        return look.get("chr", "∫"), "", ""
    return look.get("begChr", "("), look.get("sepChr", "|"), look.get("endChr", ")")


def spelled_out(formula: Element) -> Element:
    """把公式的括号和求和号换成普通的字"""

    settings = f"{formula.tag}Pr"
    before, between, after = marks(formula.tag, {look.tag: look.get("val", "") for look in formula.iterfind(f"{settings}/*")})
    spelled = Element("e")
    _write(spelled, before)
    for n, part in enumerate(part for part in formula if part.tag != settings):
        if n:
            _write(spelled, between)
        spelled.append(part)
    _write(spelled, after)
    return spelled


def _write(parent: Element, text: str) -> None:
    """加上几个字"""

    SubElement(SubElement(parent, "r"), "t").text = text
