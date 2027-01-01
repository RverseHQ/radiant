from xml.etree.ElementTree import Element, SubElement


def spelled_out(formula: Element) -> Element:
    """把公式的括号和求和号换成普通的字"""

    settings = f"{formula.tag}Pr"
    look = {setting.tag: setting.get("val", "") for setting in formula.iterfind(f"{settings}/*")}
    if formula.tag == "nary":
        before, between, after = look.get("chr", "∫"), "", ""
    else:
        before, between, after = look.get("begChr", "("), look.get("sepChr", "|"), look.get("endChr", ")")

    spelled = Element("e")
    write(spelled, before)
    for n, part in enumerate(part for part in formula if part.tag != settings):
        if n:
            write(spelled, between)
        spelled.append(part)
    write(spelled, after)
    return spelled


def write(parent: Element, text: str) -> None:
    """加上几个字"""

    SubElement(SubElement(parent, "r"), "t").text = text
