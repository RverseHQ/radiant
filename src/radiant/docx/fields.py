import re
from xml.etree.ElementTree import Element

from radiant.docx.autonumbers import AUTONUMBER, AutoNumbers
from radiant.package import find, switch, value
from radiant.symbols import SYMBOLS, symbol

PAGE = re.compile(r"\s*PAGE\b", re.IGNORECASE)
"""页码每页不同, 存下来的结果只是某一页的, 所以当作看不见"""

WITHOUT_RESULT = re.compile(r"\s*(EQ|SYMBOL|MACROBUTTON|GOTOBUTTON)\b", re.IGNORECASE)
"""看得见但不存结果的老式域, 原样写出代码, 免得内容消失"""

SYMBOL = re.compile(r'\s*SYMBOL\s+(\d+)\s.*?\\f\s*"?([^"\\]*\w)', re.IGNORECASE)
"""符号字体里的一个图形, 早年的项目符号就是这样写的"""

PHONETIC = re.compile(r"EQ .*\\o(?:\\a[lrcdj])?\(\\s\\up \d+\((.*?)\)[,;](.*)\)", re.IGNORECASE)
"""老式的注音: 抬高的读音叠在字上"""


class Fields:
    """域: 先是一段代码, 后是 Word 算出的结果, 人只看得见结果。可以一层套一层"""

    def __init__(self, numbers: AutoNumbers) -> None:
        self.numbers = numbers
        self.codes: list[str] = []
        """还没结束的各层域的代码, 读到看得见的结果时清空"""

    def is_hiding(self) -> bool:
        """现在读到的字是不是看不见"""

        return any(self.codes)

    def read(self, mark: Element) -> str:
        """读域的一个标记或一段代码, 返回不靠结果也看得见的字"""

        match mark.get("fldCharType"):
            case "begin":
                self.codes.append("")
                return _form(mark)
            case None if not self.codes:  # 不在域里的代码就是普通文字
                return mark.text or ""
            case _ if not self.codes:
                return ""
            case "separate" if not PAGE.match(self.codes[-1]):
                self.codes[-1] = ""
            case "end":
                code = self.codes.pop()
                autonumber = AUTONUMBER.match(code)
                if autonumber:
                    return self.numbers.number(*autonumber.groups())
                drawn = SYMBOL.match(code)
                if drawn and drawn[2] in SYMBOLS:
                    return symbol(drawn[2], int(drawn[1]))
                return PHONETIC.sub(r"\1\2", code.strip()) if WITHOUT_RESULT.match(code) else ""
            case None:
                self.codes[-1] += mark.text or ""
        return ""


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
