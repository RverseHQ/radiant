from xml.etree.ElementTree import Element, SubElement


def spelled_out(formula: Element) -> Element:
    """公式里的括号和求和号写在设置里, 换成普通的字"""

    look = {setting.tag: setting.get("val", "") for setting in formula.iterfind(f"{formula.tag}Pr/*")}
    spelled = Element("e")
    if formula.tag == "nary":
        _write(spelled, look.get("chr", "∫"))
        spelled.extend(formula)
        return spelled

    _write(spelled, look.get("begChr", "("))
    for n, part in enumerate(formula.findall("e")):
        if n:
            _write(spelled, look.get("sepChr", "|"))
        spelled.append(part)
    _write(spelled, look.get("endChr", ")"))
    return spelled


def _write(parent: Element, text: str) -> None:
    """加上几个字"""

    SubElement(SubElement(parent, "r"), "t").text = text
