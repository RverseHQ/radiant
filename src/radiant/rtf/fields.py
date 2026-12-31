import re
from xml.etree.ElementTree import Element, SubElement

SYMBOL = re.compile(r'\s*SYMBOL\s+(?:0x([0-9a-f]+)|(\d+)).*?\\f\s*"?([^"\\]+)', re.IGNORECASE)
"""插入的符号存成一个域: 十六进制或十进制的编码, 和字体"""

CHECKBOX, UNTOUCHED = 1, 25
"""表单域的种类, 和没勾过也没去掉过的状态"""


def read_symbol(code: str) -> Element | None:
    """域的代码是不是插入的符号, 是就写成 docx 的符号"""

    found = SYMBOL.match(code)
    if not found:
        return None

    character = int(found[1], 16) if found[1] else int(found[2])
    return Element("sym", font=found[3].strip(), char=f"{character:X}")


def add_checkbox(begin: Element, form: dict[str, int]) -> None:
    """表单域里只有老式复选框要看: 勾没勾, 没动过就看默认的"""

    if form.get("fftype") != CHECKBOX:
        return

    box = SubElement(SubElement(begin, "ffData"), "checkBox")
    SubElement(box, "default", val=str(form.get("ffdefres", 0)))
    state = form.get("ffres", 0)
    if state != UNTOUCHED:
        SubElement(box, "checked", val=str(state))
