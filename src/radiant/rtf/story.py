from typing import TYPE_CHECKING
from xml.etree.ElementTree import Element, SubElement

from radiant.docx.formulas import marks
from radiant.forms import CHECKBOX, DROPDOWN, UNTOUCHED, add_form
from radiant.rtf.groups import Group, children, numbers
from radiant.rtf.rows import RowSettings
from radiant.rtf.text import Text
from radiant.tables import Tables

if TYPE_CHECKING:
    from radiant.rtf.package import Package

PARAGRAPH_SETTINGS = {"s": "pStyle", "outlinelevel": "outlineLvl"}
"""和 docx 只是名字不同的段落设置"""

LAYOUTS = {*PARAGRAPH_SETTINGS, "ls", "ilvl", "itap"}
"""影响读出什么的段落设置"""

MARGINS = {
    "header": ("headerReference", "default"),
    "headerr": ("headerReference", "default"),
    "headerl": ("headerReference", "even"),
    "headerf": ("headerReference", "first"),
    "footer": ("footerReference", "default"),
    "footerr": ("footerReference", "default"),
    "footerl": ("footerReference", "even"),
    "footerf": ("footerReference", "first"),
}
"""各种页眉页脚的组"""


class Story:
    """把一组里的内容写成 docx 那样的段落和表格"""

    def __init__(self, package: Package, parent: Element) -> None:
        self.package = package
        self.parent = parent
        self.text = Text(package.fonts)
        self.tables = Tables(parent)
        self.row = RowSettings()
        self.layout: dict[str, int] = {}
        """现在的段落的设置"""
        self.old_list: str | None = None
        """现在的段落的老式编号"""
        self.field: Element | None = None
        """正在读的域的开头"""
        self.author = ""
        """下一条批注是谁写的"""

    def read_all(self, group: Group) -> Element:
        """从头读到尾, 返回放内容的元素"""

        self.read_items(group)
        if self.text.has_content:
            self.end_paragraph()
        self.tables.leave(0)
        return self.parent

    def read(self, group: Group) -> None:
        """读一组, 里面改的样子出了组就作废"""

        text = self.text
        kept = text.look, text.fallback, self.layout, self.old_list
        text.look, self.layout = text.look.copy(), self.layout.copy()
        self.read_items(group)
        text.look, text.fallback, self.layout, self.old_list = kept

    def read_items(self, group: Group) -> None:
        """依次读一组里的东西"""

        text = self.text
        for item in group:
            if isinstance(item, Group):
                text.skipping = 0
                self.read_group(item)
                text.skipping = 0
            elif isinstance(item, bytes):
                # 直接写的换行早去掉了, 剩下的是写成 \'0d 的, 要另起一段
                first, *rest = item[text.skipping :].replace(b"\r", b"\n").split(b"\n")
                text.skipping = max(text.skipping - len(item), 0)
                text.write_bytes(first)
                for line in rest:
                    self.end_paragraph()
                    text.write_bytes(line)
            elif text.skipping:
                text.skipping -= 1
            elif not text.read(*item):
                self.read_word(*item)

    def read_word(self, name: str, number: int | None) -> None:
        """一个管段落、表格、节或整份文档的控制字"""

        package = self.package
        match name:
            case _ if name in LAYOUTS:
                self.layout[name] = number or 0
            case "pard":
                self.layout, self.old_list = {}, None
            case "intbl":
                self.layout["itap"] = self.depth or 1
            case "par" | "\r" | "\n":
                self.end_paragraph()
            case "sect":
                self.end_paragraph(package.end_section())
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
                SubElement(package.section, "titlePg")
            case "facingp":
                SubElement(package.parts["settings"], "evenAndOddHeaders")
            case "ansicpg" | "mac" | "pc" | "pca":
                package.fonts.declare(name, number or 0)
            case "deff":
                package.fonts.default = number or 0
            case "ftnbj" | "ftntj" | "fet" if number != 0:
                package.has_footnotes = True
            case _:
                self.row.read(name, number)

    def read_group(self, group: Group) -> None:
        """更里面的一组"""

        package = self.package
        match group.name:
            case "fonttbl":
                package.fonts.read(group)
            case "stylesheet":
                package.add_styles(group)
            case "listtable":
                package.numbering.add_series(group, package.fonts)
            case "listoverridetable":
                package.numbering.add_lists(group, package.fonts)
            case "pn":
                self.old_list = package.numbering.old_list(group, package.fonts)
            case _ if group.name in MARGINS:
                package.add_margin(package.section, *MARGINS[group.name], Story(package, Element("margin")).read_all(group))
            case "footnote":
                self.read_note(group)
            case "atnauthor":
                self.author = package.fonts.plain(group)
            case "annotation":
                self.text.add(package.add_note("comment", group, self.author))
            case "field":
                self.read_field(group)
            case "formfield" if self.field is not None:
                self.read_form(self.field, group)
            case "md" | "mnary":
                self.read_formula(group)
            case "pict" if group:
                self.text.add(Element("pic"))
            case "shptxt" | "dptxbxtext":
                Story(package, self.text.add(Element("txbxContent"))).read_all(group)
            case "sp":
                self.read_shape_setting(group)
            case "nesttableprops":
                outer, self.row = self.row, RowSettings()
                self.read(group)
                self.row = outer
            case _:
                self.read(group)

    def read_field(self, group: Group) -> None:
        """域: 代码和结果"""

        text = self.text
        outer, look = (self.field, text.code), text.look
        self.field, text.code = self.add_field_mark("begin"), ""
        for code in children(group, "fldinst"):
            self.read(code)
        self.field, text.code = outer
        code_look = text.run_look

        results = [result for result in children(group, "fldrslt") if len(result) > 1]
        if results:
            self.add_field_mark("separate")
        for result in results:
            self.read(result)
        text.look = code_look  # 不靠结果的域, 看得见的字跟着代码的样子
        self.add_field_mark("end")
        text.look = look

    def add_field_mark(self, kind: str) -> Element:
        """域的开头, 代码和结果的分界, 或结尾"""

        return self.text.add(Element("fldChar", fldCharType=kind))

    def read_form(self, begin: Element, group: Group) -> None:
        """表单域的数据"""

        for form in [group, *children(group, "fftype")]:
            about = numbers(form)
            if about.get("fftype") in (CHECKBOX, DROPDOWN):
                choices = [self.package.fonts.plain(choice) for choice in children(form, "ffl")]
                add_form(begin, about["fftype"], about.get("ffres", UNTOUCHED), about.get("ffdefres", 0), choices)

    def read_formula(self, group: Group) -> None:
        """公式里带括号或求和号的一部分, 它们写在设置里, 名字比 docx 的多一个 m"""

        settings = [setting for about in children(group, f"{group.name}Pr") for setting in about if isinstance(setting, Group)]
        look = {setting.name[1:]: self.package.fonts.plain(setting) for setting in settings}
        before, between, after = marks(group.name[1:], look)
        self.text.write(before)
        for n, part in enumerate(item for item in group if isinstance(item, Group) and not item.name.endswith("Pr")):
            self.text.write(between if n else "")
            self.read(part)
        self.text.write(after)

    def read_note(self, group: Group) -> None:
        """脚注或尾注"""

        # 文件头没说明脚注放在哪里, 就是放在文末, 另一种才在页末
        is_footnote = self.package.has_footnotes != ("ftnalt" in numbers(group))
        self.text.add_note(self.package.add_note("footnote" if is_footnote else "endnote", group))

    def read_shape_setting(self, group: Group) -> None:
        """形状的一项设置, 看得见的只有图片和艺术字"""

        name = "".join(self.package.fonts.plain(item) for item in children(group, "sn"))
        if name == "gtextUNICODE" or name == "pib" and any(children(value, "pict") for value in children(group, "sv")):
            self.text.add(Element("pic"))

    @property
    def depth(self) -> int:
        """现在的段落在第几层表格里"""

        return self.layout.get("itap", 0) & 0xFF  # 坏文件里可能写着几百万层

    def end_paragraph(self, section: Element | None = None, depth: int | None = None) -> None:
        """一段读完了, depth 不为空就是一格也读完了"""

        about = Element("pPr")
        for name, tag in PARAGRAPH_SETTINGS.items():
            if name in self.layout:
                SubElement(about, tag, val=str(self.layout[name]))
        if self.old_list is None:
            self.package.numbering.old = None
        name = str(self.layout.get("ls", self.old_list))
        if name in self.package.numbering.names:
            numbered = SubElement(about, "numPr")
            SubElement(numbered, "numId", val=name)
            SubElement(numbered, "ilvl", val=str(self.layout.get("ilvl", 0)))
        if section is not None:
            about.append(section)
        # 一行还没完的时候, 中间的段落不写在表格里也算在格里
        self.tables.add(self.text.finish(about), depth or max(self.depth, self.tables.is_in_row), depth is not None)

    def end_cell(self, depth: int) -> None:
        """一格读完了"""

        self.end_paragraph(depth=max(depth, 1))

    def end_row(self, depth: int) -> None:
        """一行读完了, 最后一格可以不写结尾"""

        if self.text.has_content:
            self.end_cell(depth)
        self.tables.end_row(max(depth, 1), self.row.row())
