from __future__ import annotations

import re
from typing import TYPE_CHECKING
from xml.etree.ElementTree import Element, SubElement

from radiant.rtf.fonts import WESTERN, Font, codec
from radiant.rtf.groups import Group, children, numbers
from radiant.tables import Row, Tables

if TYPE_CHECKING:
    from radiant.rtf.package import Package

type Settings = dict[str, int]
"""一串设置"""

LOOKS = {"strike": "strike", "v": "vanish", "deleted": "deleted", "revised": "added"}
"""影响读出什么的文字设置, 不写参数就是打开"""

LAYOUTS = {"s", "outlinelevel", "ls", "ilvl", "itap"}
"""影响读出什么的段落设置"""

ELEMENTS = {"tab": "tab", "\t": "tab", "line": "br", "page": "br", "column": "br", "_": "noBreakHyphen", "chftn": "footnoteRef"}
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
    "zwj": "\u200d",
    "zwnj": "\u200c",
}
"""用控制字写的字"""

MERGES = {"clmgf": (0, "restart"), "clmrg": (0, "continue"), "clvmgf": (1, "restart"), "clvmrg": (1, "continue")}
"""格的合并: 横着还是竖着, 开头还是接着上一格"""

IDENTITY = {"ts", "tposx", "tposy", "tposnegx", "tposnegy", "trautofit"}
"""整张表才有的设置"""

SYMBOL_FIELD = re.compile(r'\s*SYMBOL\s+(\w+).*?\\f\s*"?([^"\\]+)', re.IGNORECASE)
"""插入的符号存成一个域: 编码和字体"""

OLD_CODECS = {"mac": "mac_roman", "pc": "cp437", "pca": "cp850"}
"""没有代码页的老文件, 文件头里说明是哪种电脑存的"""

CHECKBOX, UNTOUCHED = 1, 25
"""表单域的种类, 和没勾过也没去掉过的状态"""

CONTROLS = dict.fromkeys(range(32)) | {9: "\t"}
"""没有样子的字, XML 里也不会有"""


class RowSettings:
    """正在读的一行的设置"""

    def __init__(self) -> None:
        self.left = 0
        self.edges: list[int] = []
        self.merges: list[tuple[str, str]] = []
        self.merge = ["", ""]
        """下一格的合并, 写在它的右边前面"""
        self.identity: Settings = {}

    def read(self, name: str, number: int) -> None:
        """一个控制字"""

        if name in MERGES:
            direction, merge = MERGES[name]
            self.merge[direction] = merge
        elif name in IDENTITY:
            self.identity[name] = number
        elif name == "trleft":
            self.left = number
        elif name == "cellx":
            self.edges.append(number)
            self.merges.append((self.merge[0], self.merge[1]))
            self.merge = ["", ""]

    def row(self) -> Row:
        """写成行尾的样子"""

        return Row([self.left, *self.edges], self.merges, tuple(sorted(self.identity.items())))


class Story:
    """把一组里的字写成 docx 那样的段落和表格"""

    def __init__(self, package: Package, parent: Element) -> None:
        self.package = package
        self.parent = parent
        self.tables = Tables(parent)
        self.row = RowSettings()
        self.look: Settings = {}
        """现在的字的样子"""
        self.layout: Settings = {}
        """现在的段落的设置"""
        self.old_list: str | None = None
        """现在的段落的老式编号"""
        self.script = ""
        """后面写的字体给哪种字用, 空的是都用"""
        self.fallback = 1
        """每个 \\u 后面跟着几个给老软件看的字"""
        self.skipping = 0
        """还要跳过几个给老软件看的字"""
        self.half = b""
        """双字节的字刚读了一半"""
        self.paragraph = Element("p")
        self.run: Element | None = None
        self.run_look: Settings = {}
        self.field: Element | None = None
        """正在读代码的域的开头"""
        self.code = ""
        self.author = ""
        """下一条批注是谁写的"""

    def read_all(self, group: Group) -> Element:
        """从头读到尾, 返回放内容的元素"""

        self.read_items(group)
        if len(self.paragraph) or self.half:
            self.end_paragraph()
        self.tables.leave(0)
        return self.parent

    def read(self, group: Group) -> None:
        """读一组, 里面改的样子出了组就作废"""

        kept = self.look, self.layout, self.old_list, self.script, self.fallback
        self.look, self.layout = self.look.copy(), self.layout.copy()
        self.read_items(group)
        self.look, self.layout, self.old_list, self.script, self.fallback = kept

    def read_items(self, group: Group) -> None:
        """依次读一组里的东西"""

        for item in group:
            if isinstance(item, bytes):
                self.add_bytes(item[self.skipping :])
                self.skipping = max(self.skipping - len(item), 0)
            elif isinstance(item, Group):
                self.skipping = 0
                self.read_group(item)
                self.skipping = 0
            elif self.skipping:
                self.skipping -= 1
            else:
                self.read_word(*item)

    def read_word(self, name: str, number: int | None) -> None:
        """一个控制字"""

        if name in LOOKS:
            self.look[LOOKS[name]] = 1 if number is None else number
        elif name in LAYOUTS:
            self.layout[name] = number or 0
        elif name in ELEMENTS:
            SubElement(self.current_run(), ELEMENTS[name])
        elif name in CHARACTERS:
            self.add_text(CHARACTERS[name])
        else:
            self.read_command(name, number or 0)

    def read_command(self, name: str, number: int) -> None:
        """其余的控制字"""

        match name:
            case "f":
                self.look["font"] = number
                if self.script in ("", "loch"):
                    self.look["low"] = number
            case "af" if self.script == "loch":
                self.look["low"] = number
            case "loch" | "hich" | "dbch" | "rtlch":
                self.script = name
            case "ltrch":
                self.script = ""
            case "u":
                self.add_text(chr(number & 0xFFFF))
                self.skipping = self.fallback
            case "uc":
                self.fallback = number
            case "striked":
                self.look["dstrike"] = number
            case "plain":
                self.look, self.script = {}, ""
            case "pard":
                self.layout, self.old_list = {}, None
            case "intbl":
                self.layout.setdefault("itap", 1)
            case "par" | "\r" | "\n":
                self.end_paragraph()
            case "sect":
                self.end_paragraph(self.package.end_section())
            case "cell":
                self.end_cell(1)
            case "nestcell":
                self.end_cell(self.depth)
            case "row":
                self.end_row(1)
            case "nestrow":
                self.end_row(self.depth)
            case "trowd":
                self.row = RowSettings()
            case "titlepg":
                SubElement(self.package.section, "titlePg")
            case "facingp":
                SubElement(self.package.parts["settings"], "evenAndOddHeaders")
            case "ansicpg":
                self.package.codec = codec(number)
            case "mac" | "pc" | "pca":
                self.package.western = OLD_CODECS[name]
            case "deff":
                self.package.font = number
            case "ftnbj" | "ftntj":
                self.package.has_footnotes = True
            case "fet" if number:
                self.package.has_footnotes = True
            case _:
                self.row.read(name, number)

    def read_group(self, group: Group) -> None:
        """更里面的一组"""

        package = self.package
        match group.name:
            case "fonttbl":
                package.add_fonts(group)
            case "stylesheet":
                package.add_styles(group)
            case "listtable":
                package.numbering.add_series(group, package.document_codec)
            case "listoverridetable":
                package.numbering.add_lists(group, package.document_codec)
            case "pn":
                self.old_list = package.numbering.old_list(group, package.document_codec)
            case "header" | "headerl" | "headerr" | "headerf" | "footer" | "footerl" | "footerr" | "footerf":
                package.add_margin(group)
            case "footnote":
                self.add_note(group)
            case "atnauthor":
                self.author = package.plain(group)
            case "annotation":
                self.current_run().append(package.add_note("comment", group, self.author))
            case "field":
                self.read_field(group)
            case "formfield" if self.field is not None:
                for form in children(group, "fftype"):
                    add_checkbox(self.field, numbers(form))
            case "pict" if group:
                SubElement(self.current_run(), "pic")
            case "shptxt" | "dptxbxtext":
                Story(package, SubElement(self.current_run(), "txbxContent")).read_all(group)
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
        outer = self.field, self.code
        self.field, self.code = begin, ""
        for code in children(group, "fldinst"):
            self.read(code)
        symbol, look = SYMBOL_FIELD.match(self.code), self.look
        self.field, self.code = outer
        results = [result for result in children(group, "fldrslt") if len(result) > 1]
        if results or symbol:
            SubElement(self.current_run(), "fldChar", fldCharType="separate")
        if symbol:
            results = []
        for result in results:
            self.read(result)
        if not results:  # 看得见的是代码, 样子也跟着代码
            self.look = self.run_look
        if symbol:
            SubElement(self.current_run(), "sym", font=symbol[2].strip(), char=f"{int(symbol[1], 0):X}")
        SubElement(self.current_run(), "fldChar", fldCharType="end")
        self.look = look

    def read_shape_setting(self, group: Group) -> None:
        """形状的一项设置, 看得见的只有图片和艺术字"""

        name = "".join(self.package.plain(item) for item in children(group, "sn"))
        if name == "gtextUNICODE" or name == "pib" and any(children(value, "pict") for value in children(group, "sv")):
            SubElement(self.current_run(), "pic")

    @property
    def depth(self) -> int:
        """现在的段落在第几层表格里"""

        return self.layout.get("itap", 0) & 0xFF

    def font(self, use: str = "font") -> Font:
        """现在的字体"""

        fonts = self.package.fonts
        known = fonts.get(self.look.get(use, self.package.font)) or fonts.get(self.package.font)
        return known or Font("", self.package.document_codec)

    def add_bytes(self, data: bytes) -> None:
        """一串按字体的字符集编码的字。双字节的字可能拆在两组里"""

        data, self.half = self.half + data, b""
        font = self.font()
        if font.is_symbol:
            self.add_text(data.decode("latin-1"))
            return

        try:
            text = data.decode(font.codec)
        except UnicodeDecodeError as e:
            if e.start == len(data) - 1:
                data, half = data[:-1], data[-1:]
                self.add_text(data.decode(font.codec))
                self.half = half
                return
            text = data.decode(font.codec, "replace").replace("\ufffd", "?")
        self.add_text(text)

    def add_text(self, text: str) -> None:
        """写下一串字"""

        text = text.translate(CONTROLS)
        if text:
            SubElement(self.current_run(), "t" if self.field is None else "instrText").text = text
            if self.field is not None:
                self.code += text

    def current_run(self) -> Element:
        """和现在的字样子相同的 run"""

        half, self.half = self.half, b""
        if half:  # 另一半没有来, 就当它是西文
            self.add_text(half.decode(WESTERN, "replace"))
        if self.run is None or self.look != self.run_look:
            parent = SubElement(self.paragraph, "del") if self.look.get("deleted") else self.paragraph
            self.run = SubElement(parent, "r")
            self.run_look = self.look.copy()
            about = self.add_look(self.run)
            symbols = next((font for font in (self.font(), self.font("low")) if font.is_symbol), None)
            if symbols:
                SubElement(about, "rFonts", ascii=symbols.name)
        return self.run

    def add_look(self, parent: Element) -> Element:
        """现在的字的样子写成 rPr"""

        about = SubElement(parent, "rPr")
        for name in ("strike", "dstrike", "vanish"):
            if self.look.get(name):
                SubElement(about, name)
        return about

    def add_note(self, group: Group) -> None:
        """脚注或尾注。前面不是自动编号的话, 前一个字就是它的标记, docx 里标记写在后面"""

        # 文件头没说明脚注放在哪里, 就是放在文末, 另一种才在页末
        is_footnote = self.package.has_footnotes != ("ftnalt" in numbers(group))
        run = self.current_run()
        note = self.package.add_note("footnote" if is_footnote else "endnote", group)
        if len(run) and run[-1].text:
            mark = run[-1].text[-1]
            run[-1].text = run[-1].text[:-1]
            run.append(note)
            SubElement(run, "t").text = mark
        else:
            run.append(note)

    def end_paragraph(self, section: Element | None = None, depth: int | None = None) -> None:
        """一段读完了, depth 不为空就是一格也读完了"""

        if self.half:
            self.current_run()
        paragraph = Element("p")
        about = SubElement(paragraph, "pPr")
        level = self.package.headings.get(self.layout.get("s", 0), self.layout.get("outlinelevel"))
        if level is not None:
            SubElement(about, "outlineLvl", val=str(level))
        if self.old_list is None:
            self.package.numbering.old.clear()
        name = self.layout.get("ls", self.old_list)
        if name:
            numbered = SubElement(about, "numPr")
            SubElement(numbered, "numId", val=str(name))
            SubElement(numbered, "ilvl", val=str(self.layout.get("ilvl", 0)))
        own = self.add_look(about)
        for name, tag in (("added", "ins"), ("deleted", "del")):
            if self.look.get(name):
                SubElement(own, tag)
        if section is not None:
            about.append(section)
        paragraph.extend(self.paragraph)
        self.paragraph, self.run = Element("p"), None
        # 一行还没完的时候, 中间的段落不写在表格里也算在格里
        self.tables.add(paragraph, depth or max(self.depth, self.tables.is_in_row), depth is not None)

    def end_cell(self, depth: int) -> None:
        """一格读完了"""

        self.end_paragraph(depth=max(depth, 1))

    def end_row(self, depth: int) -> None:
        """一行读完了, 最后一格可以不写结尾"""

        if len(self.paragraph):
            self.end_cell(depth)
        self.tables.end_row(max(depth, 1), self.row.row())


def add_checkbox(begin: Element, form: Settings) -> None:
    """表单域里只有老式复选框要看: 勾没勾, 没动过就看默认的"""

    if form.get("fftype") != CHECKBOX:
        return

    box = SubElement(SubElement(begin, "ffData"), "checkBox")
    SubElement(box, "default", val=str(form.get("ffdefres", 0)))
    state = form.get("ffres", 0)
    if state != UNTOUCHED:
        SubElement(box, "checked", val=str(state))
