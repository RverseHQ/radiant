import re
from xml.etree.ElementTree import Element

from radiant.docx.autonumbers import AUTONUMBER, AutoNumbers
from radiant.package import find, switch, value
from radiant.symbols import symbol

PAGE = re.compile(r"\s*PAGE\b", re.IGNORECASE)
"""页码每页不同, 存下来的结果只是某一页的, 所以当作看不见"""

IGNORES_RESULT = re.compile(r"\s*(?:PAGE|SYMBOL|MACROBUTTON|GOTOBUTTON|FORMDROPDOWN|FORMCHECKBOX)\b", re.IGNORECASE)
"""这些域存了结果 Word 也不看"""


EQUATION = re.compile(r"\s*EQ\b", re.IGNORECASE)
"""老式公式, 原样写出代码, 免得内容消失"""

SYMBOL = re.compile(r'\s*SYMBOL\s+(?:0x([0-9a-f]+)|(\d+))(?:.*?\\f\s*"?([^"\\]*\w))?', re.IGNORECASE)
"""一个图形, 早年的项目符号就是这样写的: 十六进制或十进制的编码, 和字体"""

BUTTON = re.compile(r"\s*(?:MACROBUTTON|GOTOBUTTON)\s+\S+\s*(?:\\\*\s*\w+\s*)*(.*)", re.IGNORECASE | re.DOTALL)
"""点一下就运行宏或跳转的字, 写在代码的最后, 前面可能有 \\* MERGEFORMAT 这种开关"""

PHONETIC = re.compile(r"EQ .*\\o(?:\\a[lrcdj])?\(\\s\\up \d+\((.*?)\)[,;](.*)\)", re.IGNORECASE)
"""老式的注音: 抬高的读音叠在字上"""


class Fields:
    """域: 先是一段代码, 后是 Word 算出的结果, 人只看得见结果。可以一层套一层"""

    def __init__(self, numbers: AutoNumbers) -> None:
        self.numbers = numbers
        self.codes: list[str] = []
        """还没结束的各层域的代码, 读到看得见的结果时清空"""
        self.in_result: list[bool] = []
        """各层域是不是已经读到结果"""

    def is_hiding(self) -> bool:
        """现在读到的字是不是看不见"""

        return any(self.codes)

    def is_in_code(self) -> bool:
        """现在读到的字是不是代码, 不管写在哪种元素里"""

        return bool(self.in_result) and not self.in_result[-1]

    def keep(self, shown: str) -> str:
        """还在读外层的代码时, 里层显示出来的字也只是代码的一部分, 比如按钮上的公式编号"""

        if not self.is_hiding():
            return shown

        outer = max(n for n, code in enumerate(self.codes) if code)
        if not self.in_result[outer]:
            self.codes[outer] += shown
        return ""

    def read(self, mark: Element) -> str:
        """读域的一个标记或一段代码, 返回不靠结果也看得见的字"""

        match mark.get("fldCharType"):
            case "begin":
                self.codes.append("")
                self.in_result.append(False)
                return _form(mark)
            case None if not self.codes:  # 不在域里的代码就是普通文字
                return mark.text or ""
            case _ if not self.codes:
                return ""
            case "separate":
                self.in_result[-1] = True
                if not IGNORES_RESULT.match(self.codes[-1]):
                    self.codes[-1] = ""
            case "end":
                self.in_result.pop()
                return self.without_result(self.codes.pop())
            case None if self.in_result[-1]:  # 套在别的代码里的域, 结果也写成代码
                return mark.text or ""
            case None:
                self.codes[-1] += mark.text or ""
        return ""

    def without_result(self, code: str) -> str:
        """有几种域看得见却不存结果, 看代码写出来"""

        if found := AUTONUMBER.match(code):
            return self.numbers.number(*found.groups())
        if found := BUTTON.match(code):
            return found[1]
        if found := SYMBOL.match(code):
            character = int(found[1], 16) if found[1] else int(found[2])
            return symbol(found[3], character) if found[3] else chr(character)
        return PHONETIC.sub(r"\1\2", code.strip()) if EQUATION.match(code) else ""


def without_unfinished(parent: Element) -> Element:
    """去掉没有结尾的域的开头。Word 当这种域不存在, 代码也照样显示"""

    unfinished = []
    for mark in parent.iter("fldChar"):
        match mark.get("fldCharType"):
            case "begin":
                unfinished.append(mark)
            case "end" if unfinished:
                unfinished.pop()
    for mark in unfinished:
        mark.tag = "unfinished"
    return parent


def _form(begin: Element) -> str:
    """老式的复选框和下拉框没有结果, 勾没勾, 选了哪个写在域的开头"""

    box = find(begin, "ffData/checkBox")
    if box is not None:
        state = "default" if box.find("checked") is None else "checked"
        return "☒" if switch(box, state) else "☐"

    choices = find(begin, "ffData/ddList")
    if choices is None:
        return ""

    chosen = int(value(choices, "result") or value(choices, "default") or 0)
    entries = [entry.get("val", "") for entry in choices.findall("listEntry")]
    return entries[chosen] if chosen < len(entries) else ""
