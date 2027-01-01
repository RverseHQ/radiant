import re
from bisect import bisect_left
from collections.abc import Iterator
from typing import NamedTuple
from xml.etree.ElementTree import Element

from radiant.docx.autonumbers import AutoNumbers
from radiant.docx.fields import Fields, without_unfinished
from radiant.docx.notes import Notes
from radiant.docx.numbering import Numbering
from radiant.docx.powers import powers, raise_up
from radiant.docx.runs import character, contents, runs, settings
from radiant.docx.styles import BODY, CAPITALS, STRIKES, Styles
from radiant.markdown import capitals, check_size, escape_start, inline, strike_out, write_table
from radiant.package import Parts, find, switch, value
from radiant.symbols import standard

SLIVER = 6
"""比这还窄的列看不见, 单位是二十分之一磅"""

PAGE_NUMBER = re.compile(r"\W*+(?:第[\W\d]*页|page)?\W*+(?:(?:共|of)[\W\d]*+页?)?\W*+", re.IGNORECASE)
"""页码不写, 它旁边只剩这些字的一行也就不用写: 第 页 共 5 页"""

NO_SETTINGS = Element("pPr")
"""什么都没写的段落设置"""


class Kind(NamedTuple):
    """段落的设置决定的几件事"""

    style: str | None
    member: tuple[str | None, int] | None
    """属于哪个列表的哪一级"""
    mark: str
    """标题前面的 #, 不是标题就没有"""


class Line(NamedTuple):
    """读出来的一行"""

    mark: str
    """标题前面的 #"""
    label: str
    """编号"""
    text: str
    in_body: bool
    """不在格里, 行首的字可能被读成标记"""

    def markdown(self) -> list[str]:
        """写成 Markdown, 没有看得见的字就不写"""

        line = inline(self.label + powers(standard(self.text)))
        if not line:
            return []
        if self.in_body:
            return [self.mark + (line if self.label else escape_start(line))]
        return [line]


def read(package: Parts) -> str:
    """把 docx 读成 Markdown, 内容和人在 Word 里看到的一致"""

    return Reader(package).read()


class Reader:
    """从头到尾读一份文档"""

    def __init__(self, package: Parts) -> None:
        self.package = package
        self.body = without_unfinished(next(package.root.iter("body")))
        self.styles = Styles(package.part("styles"))
        self.numbering = Numbering(package.part("numbering"), self.styles)
        self.notes = Notes(package)
        self.autonumbers = AutoNumbers(self.styles)
        self.fields = Fields(self.autonumbers)
        self.spaces = package.root.get("space", "")
        """整份文档首尾的空白怎么算, Word 2003 XML 写在最外层, 别的写在每段字上"""
        self.even_pages = switch(package.part("settings"), "evenAndOddHeaders")
        self.kinds: dict[tuple[str | None, ...], Kind] = {}
        """见过的各种段落设置"""
        self.margins: dict[tuple[str, str], str] = {}
        """每一种页眉页脚现在是哪个部件, 一节没有另设的就和上一节相同"""
        self.begun: Line | None = None
        """段落标记藏起来的一段, 下一段接着写在同一行"""
        self.written: dict[str, list[str]] = {}
        """写过的页眉页脚, 按部件找"""

    def read(self) -> str:
        """逐节读, 每节前后是它的页眉页脚"""

        document, section = [], []
        for element in blocks(self.body):
            section += self.block(element, in_body=True)
            if not self.begun:
                section += self.notes.take_nearby()
            about = element.find("pPr")
            ending = None if about is None else about.find("sectPr")  # 一节的设置写在它最后一段里
            if ending is not None:
                document += self.with_margins(section + self.rest(), ending)
                section = []
        document += self.with_margins(section + self.rest(), self.body.find("sectPr"))
        return "\n\n".join(document + self.notes.at_end) + "\n"

    def with_margins(self, section: list[str], settings: Element | None) -> list[str]:
        """一节的内容加上页眉页脚"""

        if settings is None:
            return section
        return self.margin(settings, "headerReference") + section + self.margin(settings, "footerReference")

    def margin(self, settings: Element, tag: str) -> list[str]:
        """一节的页眉或页脚, 写过的不重复, 只剩页码的不写"""

        # 首页和偶数页可以单独设, 没启用时文件里也可能留着
        enabled = {"default": True, "first": switch(settings, "titlePg"), "even": self.even_pages}
        for reference in settings.findall(tag):
            self.margins[tag, reference.get("type", "")] = self.package.linked[reference.attrib["id"]][1]
        lines = []
        for (place, kind), path in self.margins.items():
            if place != tag or path in self.written or not enabled.get(kind, True):  # 没写或写错种类的, Word 当成平常的
                continue
            content = self.lines(without_unfinished(self.package.parse(path)))
            content = [line for line in content if not PAGE_NUMBER.fullmatch(line)]
            if content not in self.written.values():
                lines += content
            self.written[path] = content
        return lines

    def block(self, element: Element, in_body: bool) -> list[str]:
        """一个段落或表格"""

        match element.tag:
            case "p":
                return self.paragraph(element, in_body)
            case "altChunk":
                return self.rest() + chunk(element)
        before, rows = self.rest(), self.rows(element)
        return [*before, write_table(rows)] if in_body else [*before, *map(" | ".join, rows)]

    def lines(self, parent: Element) -> list[str]:
        """单元格、文本框、注和页眉页脚里的内容: 不分标题, 表格的一行写成普通的一行"""

        return [line for element in blocks(parent) for line in self.block(element, in_body=False)] + self.rest()

    def rows(self, table: Element) -> list[list[str]]:
        """表格各行, 合并的格只在左上角写一次, 其余留空"""

        rows = []
        slivers = find_slivers(table)
        merged: set[tuple[int, int]] = set()  # 上一行里上下合并的格, 从第几列起占几列
        for row in blocks(table):
            column = int(value(row, "trPr/gridBefore") or 0)
            check_size(len(rows) + 1, column)
            cells = [""] * (column - bisect_left(slivers, column))
            above, merged = merged, set()
            beside = False  # 左边的格是不是左右合并的
            for cell in blocks(row):
                place = column, int(value(cell, "tcPr/gridSpan") or 1)
                column += place[1]
                check_size(len(rows) + 1, column)
                down, across = find(cell, "tcPr/vMerge"), find(cell, "tcPr/hMerge")
                # 说是并进了别的格, 那边却没有能并的, 就还看得见
                covered = (continues(down) and place in above) or (continues(across) and beside)
                text = "" if covered else "<br>".join(self.lines(cell))
                if text:  # 占的列再窄, 字也不能丢
                    cells.append(text)
                cells += [""] * (column - bisect_left(slivers, column) - len(cells))
                beside = across is not None
                if down is not None:
                    merged.add(place)
            rows.append(cells)
        return rows

    def paragraph(self, paragraph: Element, in_body: bool) -> list[str]:
        """一段一行, 段里的文本框跟在后面"""

        begun, self.begun = self.begun, None
        about = paragraph.find("pPr")
        if about is None:
            about = NO_SETTINGS
        style, member, mark = self.kind(about)

        label = self.numbering.label(*member, about, style) if member and not is_break(paragraph, about) else ""
        self.autonumbers.start(about, style)
        text, boxes = self.text(paragraph, style)
        if not (begun or label or text):
            return boxes

        if begun:  # 编号和标题都看前一段, 这一段的编号不显示
            line = begun._replace(text=begun.text + text)
        else:
            line = Line(mark, label, text, in_body)

        if "vanish" not in self.styles.look(about.find("rPr"), style).switches:
            return line.markdown() + boxes
        if line.text:  # 没有字的话整段都藏起来了, 编号也不显示
            self.begun = line
        return boxes

    def rest(self) -> list[str]:
        """段落标记藏起来, 后面却没有段落可接的那一段"""

        begun, self.begun = self.begun, None
        return begun.markdown() if begun else []

    def kind(self, about: Element) -> Kind:
        """看段落的设置"""

        numbered = about.find("numPr")
        key = value(about.find("pStyle")), value(about.find("outlineLvl")), value(numbered, "numId"), value(numbered, "ilvl")
        if key not in self.kinds:
            self.kinds[key] = self.read_kind(about)
        return self.kinds[key]

    def read_kind(self, about: Element) -> Kind:
        """没见过的段落设置"""

        style = self.styles.of(about)
        level = self.styles.level(about, style)
        if value(self.styles.inherit(style, "name")) == "Title":
            level = 0  # “标题”样式可以没有大纲级别, 但看上去就是文档的大标题
        mark = "#" * min(level + 1, 6) + " " if level < BODY else ""
        return Kind(style, self.numbering.member(about, style), mark)

    def text(self, paragraph: Element, style: str | None) -> tuple[str, list[str]]:
        """段落里看得见的字, 和不在行内的文本框"""

        text, boxes = "", []
        for run, deleted in runs(paragraph):
            switches, font, is_raised = self.styles.look(settings(run), style)
            struck = deleted or switches & STRIKES
            for element in contents(run):
                shown = ""
                match element.tag:
                    case "fldChar" | "instrText" | "delInstrText":
                        shown = self.fields.read(element)
                    case "t" | "delText" if self.fields.codes and self.fields.is_in_code():
                        shown = self.fields.read(element)
                    case _ if "vanish" in switches:
                        pass
                    case "txbxContent":
                        boxes += self.lines(element)
                    case "footnoteReference" | "endnoteReference" | "commentReference":
                        note = self.notes.take(element)
                        text += self.notes.add(element.tag, note.get("author"), "<br>".join(self.lines(note)))
                    case _:
                        shown = character(element, font, self.spaces)
                        if switches & CAPITALS:
                            shown = capitals(shown)
                if is_raised and shown:
                    shown = raise_up(shown)
                if shown and self.fields.codes:
                    shown = self.fields.keep(shown)
                text += strike_out(shown) if struck else shown
        return text, boxes


def chunk(element: Element) -> list[str]:
    """嵌进来的整份文件, 已经读成了 Markdown"""

    return [line for line in (element.text or "").rstrip("\n").split("\n\n") if line]


def blocks(parent: Element) -> Iterator[Element]:
    """依次给出里面的段落、表格、行或格, 不管外面包了几层内容控件"""

    for element in parent:
        if element.tag in ("p", "tbl", "tr", "tc", "altChunk"):
            yield element
        else:
            yield from blocks(element)


def is_break(paragraph: Element, about: Element) -> bool:
    """只有一个分节符的段落, 看上去不是一段, 没有编号, 也不占数"""

    return about.find("sectPr") is not None and next(paragraph.iter("r"), None) is None


def find_slivers(table: Element) -> list[int]:
    """窄得看不见的列。Word 把 .doc 另存成 docx 时, 会把合并掉的格压成这样"""

    grid = table.find("tblGrid")
    columns = [] if grid is None else grid.findall("gridCol")
    return [n for n, column in enumerate(columns) if float(column.get("w", SLIVER)) < SLIVER]  # 有的软件写成小数


def continues(merge: Element | None) -> bool:
    """是不是接着合并, 而不是合并的第一格"""

    return merge is not None and merge.get("val") != "restart"
