from collections.abc import Iterable
from xml.etree.ElementTree import Element, SubElement

from radiant.doc.binary import block, number

HEAD = b"\xff\xff\xff\xff"
"""表单域的数据这样开头, 不是的话就是超链接的"""

CHECKBOX, DROPDOWN = 1, 2
"""两种没有结果的表单域, 另一种是填字的"""

UNTOUCHED = 25
"""没动过的状态, 看默认的"""


def read_form(begin: Element, data: bytes) -> None:
    """域附带的一块数据, .doc、Word 2003 XML 和网页里都是这样存的"""

    flags = number(data[4:6])
    kind = flags & 3
    if not data.startswith(HEAD) or kind not in (CHECKBOX, DROPDOWN):
        return

    at = 14 + number(data[10:12]) * 2  # 前面是域的名字
    default = number(data[at : at + 2])
    at += 2
    choices = []
    if kind == DROPDOWN:
        for _ in range(5):  # 格式, 帮助和宏的名字
            at += 4 + number(data[at : at + 2]) * 2
        count = number(data[at + 2 : at + 4])
        at += 6
        for _ in range(count):
            choice = block(data, at, unit=2)
            at += 2 + len(choice)
            choices.append(choice.decode("utf-16-le", "replace"))
    add_form(begin, kind, flags >> 2 & 0x1F, default, choices)


def add_form(begin: Element, kind: int, state: int, default: int, choices: Iterable[str]) -> None:
    """老式复选框勾没勾, 下拉框选了哪个, 写在域的开头里"""

    box = SubElement(SubElement(begin, "ffData"), "checkBox" if kind == CHECKBOX else "ddList")
    SubElement(box, "default", val=str(default))
    if state != UNTOUCHED:
        SubElement(box, "checked" if kind == CHECKBOX else "result", val=str(state))
    for choice in choices:
        SubElement(box, "listEntry", val=choice)
