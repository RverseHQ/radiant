import re
from bisect import bisect_left
from collections.abc import Iterator
from typing import NamedTuple
from xml.etree.ElementTree import Element

from radiant.docx.autonumbers import AutoNumbers
from radiant.docx.fields import PAGE, Fields, without_unfinished
from radiant.docx.formulas import spelled_out
from radiant.docx.notes import Notes
from radiant.docx.numbering import Numbering
from radiant.docx.powers import powers, raise_up
from radiant.docx.styles import BODY, CAPITALS, STRIKES, Styles
from radiant.markdown import BR, IMAGE, capitals, escape_start, inline, strike_out, write_table
from radiant.package import Parts, find, switch, value
from radiant.symbols import PRIVATE, standard, symbol, symbols

SLIVER = 6
"""比这还窄的列看不见, 单位是二十分之一磅"""

PAGE_NUMBER = re.compile(r"\W*(?:第[\W\d]*页|page)?\W*(?:(?:共|of)[\W\d]*页?)?\W*", re.IGNORECASE)
"""页码不写, 它旁边只剩这些字的一行也就不用写: 第 页 共 5 页"""

DOT = {"0", "1", ".05pt"}
"""旧式图形的长宽都是这样, 就只是一个点。不带单位的是所在那一组的坐标"""

POINT = 12700
"""新式图形的长宽按这个单位算是一磅"""

NO_SETTINGS = Element("pPr")
"""什么都没写的段落设置"""


class Kind(NamedTuple):
    """段落的设置决定的几件事"""

    style: str | None
    member: tuple[str | None, int] | None
    """属于哪个列表的哪一级"""
    mark: str
    """标题前面的 #, 不是标题就没有"""


def read(package: Parts) -> str:
    """把 docx 读成 Markdown, 内容和人在 Word 里看到的一致"""

    return Reader(package).read()


class Line(NamedTuple):
    """一行里已经读出来的"""

    mark: str
    """标题前面的 #"""
    label: str
    """编号"""
    text: str
    in_body: bool
    """不在格里, 行首的字可能被读成标记"""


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
        self.written: list[list[str]] = []
        """写过的页眉页脚"""

    def read(self) -> str:
        """逐节读, 每节前后是它的页眉页脚"""

        document, section = [], []
        for element in _blocks(self.body):
            section += self.block(element)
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
            if place != tag or not enabled.get(kind, True):  # 没写或写错种类的, Word 当成平常的
                continue
            content = self.lines(without_unfinished(self.package.parse(path)))
            content = [line for line in content if not PAGE_NUMBER.fullmatch(line)]
            if content not in self.written:
                self.written.append(content)
                lines += content
        return lines

    def block(self, element: Element) -> list[str]:
        """正文里的一个段落或表格, 里面的注跟在后面"""

        match element.tag:
            case "p":
                lines = self.paragraph(element, in_body=True)
            case "altChunk":
                lines = self.rest() + _chunk(element)
            case _:
                lines = [*self.rest(), write_table(self.rows(element))]
        return lines if self.begun else lines + self.notes.take_nearby()

    def lines(self, parent: Element) -> list[str]:
        """单元格、文本框、注和页眉页脚里的内容: 不分标题, 表格的一行写成普通的一行"""

        lines = []
        for element in _blocks(parent):
            match element.tag:
                case "p":
                    lines += self.paragraph(element, in_body=False)
                case "altChunk":
                    lines += self.rest() + _chunk(element)
                case _:
                    lines += [*self.rest(), *(" | ".join(row) for row in self.rows(element))]
        return lines + self.rest() if self.begun else lines

    def one_line(self, parent: Element) -> str:
        """里面的内容写成一行"""

        return "<br>".join(self.lines(parent))

    def rows(self, table: Element) -> list[list[str]]:
        """表格各行, 合并的格只在左上角写一次, 其余留空"""

        rows = []
        slivers = _slivers(table)
        merged: set[tuple[int, int]] = set()  # 上一行里上下合并的格, 从第几列起占几列
        for row in _blocks(table):
            column = int(value(row, "trPr/gridBefore") or 0)
            cells = [""] * (column - bisect_left(slivers, column))
            above, merged = merged, set()
            beside = False  # 左边的格是不是左右合并的
            for cell in _blocks(row):
                place = column, int(value(cell, "tcPr/gridSpan") or 1)
                column += place[1]
                down, across = find(cell, "tcPr/vMerge"), find(cell, "tcPr/hMerge")
                # 说是并进了别的格, 那边却没有能并的, 就还看得见
                covered = (_continues(down) and place in above) or (_continues(across) and beside)
                text = "" if covered else self.one_line(cell)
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

        label = self.numbering.label(*member, about, style) if member and not _is_break(paragraph, about) else ""
        self.autonumbers.start(about, style)
        text, boxes = self.text(paragraph, style)
        if not (begun or label or text):
            return boxes

        is_hidden = "vanish" in self.styles.look(about.find("rPr"), style).switches  # 藏起来的是段落标记
        if begun:
            mark, label, text = begun.mark, begun.label, begun.text + text  # 编号和标题都看前一段, 这一段的编号不显示
        elif is_hidden and not text:
            return boxes  # 整段都藏起来, 编号也不显示

        if is_hidden:
            self.begun = Line(mark, label, text, in_body)
            return boxes
        return _written(mark, label, text, in_body) + boxes

    def rest(self) -> list[str]:
        """段落标记藏起来, 后面却没有段落可接的那一段"""

        begun, self.begun = self.begun, None
        return _written(*begun) if begun else []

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
        for run, deleted in _runs(paragraph):
            switches, font, is_raised = self.styles.look(_settings(run), style)
            hidden = "vanish" in switches
            struck = deleted or not STRIKES.isdisjoint(switches)
            for element in _contents(run):
                shown = ""
                match element.tag:
                    case "fldChar" | "instrText" | "delInstrText":
                        shown = self.fields.read(element)
                    case _ if hidden:
                        pass
                    case "txbxContent" | "footnoteReference" | "endnoteReference" | "commentReference" if (
                        self.fields.is_hiding()
                    ):
                        pass
                    case "txbxContent":
                        boxes += self.lines(element)
                    case "footnoteReference" | "endnoteReference" | "commentReference":
                        text += self.notes.add(element, self.one_line(self.notes.content(element)))
                    case _:
                        shown = _character(element, font, self.spaces)
                        if not CAPITALS.isdisjoint(switches):
                            shown = capitals(shown)
                if is_raised and shown:
                    shown = raise_up(shown)
                if self.fields.codes:
                    shown = self.fields.keep(shown)
                text += strike_out(shown) if struck else shown
        return text, boxes


def _written(mark: str, label: str, text: str, in_body: bool) -> list[str]:
    """一行写成 Markdown, 没有看得见的字就不写"""

    line = inline(label + powers(PRIVATE.sub(standard, text)))
    if not line:
        return []
    if in_body:
        return [mark + (line if label else escape_start(line))]
    return [line]


def _chunk(element: Element) -> list[str]:
    """嵌进来的整份文件, 已经读成了 Markdown"""

    return [line for line in (element.text or "").rstrip("\n").split("\n\n") if line]


def _blocks(parent: Element) -> Iterator[Element]:
    """依次给出里面的段落、表格、行或格, 不管外面包了几层内容控件"""

    for element in parent:
        if element.tag in ("p", "tbl", "tr", "tc", "altChunk"):
            yield element
        else:
            yield from _blocks(element)


def _runs(parent: Element, deleted: bool = False) -> Iterator[tuple[Element, bool]]:
    """依次给出段落里的 run, 也就是样子相同的一串字, 和它是不是在修订里被删掉"""

    for element in parent:
        match element.tag:
            case "r":
                yield element, deleted
            case "pPr":
                pass
            case "fldSimple" if PAGE.match(element.get("instr", "")):
                pass
            case "d" | "nary":
                yield from _runs(spelled_out(element), deleted)
            case "del" | "moveFrom":
                yield from _runs(element, deleted=True)
            case _:
                yield from _runs(element, deleted)


def _contents(parent: Element) -> Iterator[Element]:
    """依次给出 run 里的每个元素, 不进文本框"""

    for element in parent:
        match element.tag:
            case "rPr" | "shapetype":
                pass
            case "shape" | "rect" | "roundrect" | "group" | "anchor" | "inline" if _is_unseen(element):
                pass
            case "AlternateContent":  # 同一样东西的新旧两种写法, 只读第一种
                yield from _contents(element[0])
            case "txbxContent":
                yield element
            case _:
                yield element
                if len(element):
                    yield from _contents(element)


def _is_break(paragraph: Element, about: Element) -> bool:
    """只有一个分节符的段落, 看上去不是一段, 没有编号, 也不占数"""

    return about.find("sectPr") is not None and next(paragraph.iter("r"), None) is None


def _is_unseen(drawing: Element) -> bool:
    """图形藏起来了, 或小得只是一个点。电子印章和水印用这种图形存数据"""

    extent, about = drawing.find("extent"), drawing.find("docPr")
    if extent is not None and about is not None:  # 新的写法, 大小的单位是 12700 分之一磅
        return about.get("hidden") in ("1", "true") or max(int(extent.get("cx", 0)), int(extent.get("cy", 0))) < POINT

    look = dict(setting.split(":", 1) for setting in drawing.get("style", "").split(";") if ":" in setting)
    return look.get("visibility") == "hidden" or DOT >= {look.get("width"), look.get("height")}


def _character(element: Element, font: str, spaces: str) -> str:
    """用这种字体写的一个元素看上去是什么字, 看不见的是空串"""

    match element.tag:
        case "t" | "delText":
            text = element.text or ""
            if element.get("space", spaces) != "preserve":  # 没说要保留, 首尾的空白就只是 XML 的排版, 中文空格不算
                text = text.strip(" \t\r\n")
            return symbols(font, text.replace("\n", " "))
        case "sym":
            return symbol(element.get("font", ""), int(element.attrib["char"], 16))
        case "symEx":  # 表情, 旁边备用的写法才是普通的字
            return chr(int(element.attrib["char"], 16))
        case "tab" | "ptab":
            return "\t"
        case "br" | "cr":
            return BR
        case "noBreakHyphen":
            return "-"
        case "pic" | "chart" | "relIds" | "textpath":  # 后两个是智能图形和艺术字
            return IMAGE
        case "imagedata" if element.get("id"):  # 旧式图片, 没有编号的只是形状的填充
            return IMAGE
    return ""


def _settings(run: Element) -> Element | None:
    """run 的设置, 公式的有两份, 后一份才是平常的"""

    looks = run.findall("rPr")
    return looks[-1] if looks else None


def _slivers(table: Element) -> list[int]:
    """窄得看不见的列。Word 把 .doc 另存成 docx 时, 会把合并掉的格压成这样"""

    grid = table.find("tblGrid")
    columns = [] if grid is None else grid.findall("gridCol")
    return [n for n, column in enumerate(columns) if int(column.get("w", SLIVER)) < SLIVER]


def _continues(merge: Element | None) -> bool:
    """是不是接着合并, 而不是合并的第一格"""

    return merge is not None and merge.get("val") != "restart"
