from __future__ import annotations

import re
from typing import TYPE_CHECKING
from xml.etree.ElementTree import Element, SubElement

from radiant.rtf.fonts import Font, codec
from radiant.rtf.groups import Group
from radiant.rtf.numbering import children, numbers
from radiant.rtf.styles import LAYOUTS, LOOKS, Settings, add_paragraph_settings, add_run_settings
from radiant.tables import Row, Tables

if TYPE_CHECKING:
    from radiant.rtf.package import Package

ELEMENTS = {"tab": "tab", "line": "br", "page": "br", "column": "br", "lbr": "br", "_": "noBreakHyphen", "\t": "tab"}
"""有自己的元素的字"""

CHARACTERS = {
    "~": "\xa0",
    "emdash": "—",
    "endash": "–",
    "emspace": "\u2003",
    "enspace": "\u2002",
    "qmspace": "\u2005",
    "bullet": "•",
    "lquote": "‘",
    "rquote": "’",
    "ldblquote": "“",
    "rdblquote": "”",
}
"""用控制字写的字"""

MERGES = {"clmgf": (0, "restart"), "clmrg": (0, "continue"), "clvmgf": (1, "restart"), "clvmrg": (1, "continue")}
"""格的合并: 横着还是竖着, 开头还是接着上一格"""

SYMBOL_FIELD = re.compile(r'\s*SYMBOL\s+(\S+).*?\\f\s*"([^"]+)"', re.IGNORECASE)
"""插入的符号存成一个域"""

CHECKBOX, UNTOUCHED = 1, 25
"""表单域的种类, 和没勾过也没去掉过的状态"""

CONTROLS = {code: None for code in range(32)} | {9: "\t"}
"""XML 里不会有的字"""


class RowSettings:
    """正在读的一行的设置"""

    def __init__(self) -> None:
        self.left = 0
        self.edges: list[int] = []
        self.merges: list[tuple[str, str]] = []
        self.merge = ["", ""]
        """下一格的合并, 写在它的右边前面"""

    def row(self) -> Row:
        return Row([self.left, *self.edges], self.merges)


class Story:
    """把一组里的字写成 docx 那样的段落和表格"""

    def __init__(self, package: Package, parent: Element) -> None:
        self.package = package
        self.parent = parent
        self.tables = Tables(parent)
        self.look: Settings = {}
        """现在的字的样子"""
        self.layout: Settings = {}
        """现在的段落的设置"""
        self.fallback = 1
        """每个 \\u 后面跟着几个给老软件看的字"""
        self.skipping = 0
        """还要跳过几个给老软件看的字"""
        self.is_code = False
        """在读域的代码"""
        self.code = ""
        self.paragraph = Element("p")
        self.run: Element | None = None
        self.run_look: Settings = {}
        self.row = RowSettings()
        self.author = ""

    def read_all(self, group: Group) -> Element:
        """从头读到尾, 返回放内容的元素"""

        self.read(group)
        if len(self.paragraph):
            self.end_paragraph(self.depth)
        self.tables.leave(0)
        return self.parent

    def read(self, group: Group) -> None:
        """读一组, 里面改的样子出了组就作废"""

        kept = self.look, self.layout, self.fallback
        self.look, self.layout = self.look.copy(), self.layout.copy()
        for item in group:
            if isinstance(item, bytes):
                self.add_bytes(item)
            elif isinstance(item, Group):
                self.skipping = 0
                self.read_group(item)
            else:
                self.read_word(*item)
        self.look, self.layout, self.fallback = kept
        self.skipping = 0

    def read_word(self, name: str, number: int | None) -> None:
        """一个控制字"""

        if name in LOOKS:
            self.look[LOOKS[name]] = 1 if number is None else number
        elif name in LAYOUTS:
            self.layout[LAYOUTS[name]] = number or 0
        elif name in ELEMENTS:
            SubElement(self.current_run(), ELEMENTS[name])
        elif name in CHARACTERS:
            self.add_text(CHARACTERS[name])
        elif name in MERGES:
            direction, merge = MERGES[name]
            self.row.merge[direction] = merge
        else:
            self.read_command(name, number)

    def read_command(self, name: str, number: int | None) -> None:
        match name:
            case "f":
                self.look["font"] = number or 0
            case "u":
                self.add_text(chr((number or 0) & 0xFFFF))
                self.skipping = self.fallback
            case "uc":
                self.fallback = number or 0
            case "plain":
                self.look = {}
            case "pard":
                self.layout = {}
            case "deleted" | "revised":
                self.look[name] = 1 if number is None else number
            case "intbl":
                self.layout.setdefault("depth", 1)
            case "itap":
                self.layout["depth"] = number or 0
            case "par" | "\r" | "\n":
                self.end_paragraph(self.depth)
            case "sect":
                self.end_paragraph(0, self.package.end_section())
            case "cell":
                self.end_paragraph(1, ends_cell=True)
            case "nestcell":
                self.end_paragraph(max(self.depth, 1), ends_cell=True)
            case "row":
                self.tables.end_row(1, self.row.row())
            case "nestrow":
                self.tables.end_row(max(self.depth, 1), self.row.row())
            case "trowd":
                self.row = RowSettings()
            case "trleft":
                self.row.left = number or 0
            case "cellx":
                self.row.edges.append(number or 0)
                self.row.merges.append((self.row.merge[0], self.row.merge[1]))
                self.row.merge = ["", ""]
            case "titlepg":
                SubElement(self.package.section, "titlePg")
            case "facingp":
                SubElement(self.package.parts["settings"], "evenAndOddHeaders")
            case "ansicpg":
                self.package.codec = codec(number or 0)
            case "mac":
                self.package.codec = "mac_roman"
            case "pc":
                self.package.codec = "cp437"
            case "pca":
                self.package.codec = "cp850"
            case "deff":
                self.package.font = number or 0

    def read_group(self, group: Group) -> None:
        """更里面的一组"""

        match group.name:
            case "fonttbl" | "stylesheet" | "listtable" | "listoverridetable":
                self.package.read_table(group)
            case "header" | "headerl" | "headerr" | "headerf" | "footer" | "footerl" | "footerr" | "footerf":
                self.package.add_margin(group)
            case "footnote":
                kind = "endnote" if "ftnalt" in numbers(group) else "footnote"
                self.current_run().append(self.package.add_note(kind, group))
            case "atnauthor":
                self.author = self.package.plain(group)
            case "annotation":
                self.current_run().append(self.package.add_note("comment", group, self.author))
            case "field":
                self.read_field(group)
            case "pict":
                SubElement(self.current_run(), "pic")
            case "shptxt" | "dptxbxtext":
                Story(self.package, SubElement(self.current_run(), "txbxContent")).read_all(group)
            case "sp":
                self.read_shape_setting(group)
            case "upr":
                for better in children(group, "ud"):
                    self.read(better)
            case "nesttableprops":
                outer, self.row = self.row, RowSettings()
                self.read(group)
                self.row = outer
            case _:
                self.read(group)

    def read_field(self, group: Group) -> None:
        """域: 代码和结果"""

        begin = SubElement(self.current_run(), "fldChar", fldCharType="begin")
        outer = self.code, self.is_code
        self.code, self.is_code = "", True
        for code in children(group, "fldinst"):
            self.read(code)
            add_checkbox(begin, code)
        symbol = SYMBOL_FIELD.match(self.code)
        look = self.run_look
        self.code, self.is_code = outer
        SubElement(self.current_run(), "fldChar", fldCharType="separate")
        if symbol:
            run = SubElement(self.paragraph, "r")
            add_run_settings(run, look)
            SubElement(run, "sym", font=symbol[2], char=f"{int(symbol[1], 0):X}")
            self.run = None
        else:
            for result in children(group, "fldrslt"):
                self.read(result)
        SubElement(self.current_run(), "fldChar", fldCharType="end")

    def read_shape_setting(self, group: Group) -> None:
        """形状的一项设置, 看得见的只有图片和艺术字"""

        names = [self.package.plain(item) for item in children(group, "sn")]
        values = children(group, "sv")
        if names == ["pib"] and values and children(values[0], "pict") or names == ["gtextUNICODE"]:
            SubElement(self.current_run(), "pic")

    @property
    def depth(self) -> int:
        """现在的段落在第几层表格里"""

        return self.layout.get("depth", 0) & 0xFF

    @property
    def font(self) -> Font:
        """现在的字体"""

        return self.package.fonts.get(self.look.get("font", self.package.font)) or Font("", self.package.codec)

    def add_bytes(self, data: bytes) -> None:
        """一串按字体的字符集编码的字"""

        font = self.font
        data = data[self.skipping :]
        self.skipping = 0
        if font.is_symbol and not self.is_code:
            self.add_text(data.decode("latin-1"))
        else:
            self.add_text(data.decode(font.codec, "replace"))

    def add_text(self, text: str) -> None:
        """写下一串字"""

        text = text.translate(CONTROLS)
        if not text:
            return
        run = self.current_run()
        if self.is_code:
            self.code += text
            SubElement(run, "instrText").text = text
        elif self.font.is_symbol:
            for character in text:
                if character <= " ":
                    SubElement(run, "t").text = character
                else:
                    SubElement(run, "sym", font=self.font.name, char=f"{ord(character):X}")
        else:
            SubElement(run, "t").text = text

    def current_run(self) -> Element:
        """和现在的字样子相同的 run"""

        if self.run is None or self.look != self.run_look:
            parent = SubElement(self.paragraph, "del") if self.look.get("deleted") else self.paragraph
            self.run = SubElement(parent, "r")
            self.run_look = self.look.copy()
            add_run_settings(self.run, self.look)
        return self.run

    def end_paragraph(self, depth: int, section: Element | None = None, ends_cell: bool = False) -> None:
        """一段读完了"""

        paragraph = Element("p")
        about = add_paragraph_settings(paragraph, self.layout)
        own = add_run_settings(about, self.look)
        for name, tag in (("revised", "ins"), ("deleted", "del")):
            if self.look.get(name):
                SubElement(own, tag)
        if section is not None:
            about.append(section)
        paragraph.extend(self.paragraph)
        self.tables.add(paragraph, depth, ends_cell)
        self.paragraph = Element("p")
        self.run = None


def add_checkbox(begin: Element, code: Group) -> None:
    """表单域里只有老式复选框要看: 勾没勾, 没动过就看默认的"""

    for form in children(code, "formfield"):
        about = numbers(form)
        if about.get("fftype") == CHECKBOX:
            box = SubElement(SubElement(begin, "ffData"), "checkBox")
            SubElement(box, "default", val=str(about.get("ffdefres", 0)))
            state = about.get("ffres", UNTOUCHED)
            if state != UNTOUCHED:
                SubElement(box, "checked", val=str(state))
