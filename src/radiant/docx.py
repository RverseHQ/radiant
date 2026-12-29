import re
import zlib
from collections.abc import Iterator
from io import BytesIO
from xml.etree.ElementTree import Element, ParseError
from zipfile import BadZipFile, ZipFile

from radiant.fields import Fields
from radiant.markdown import BR, IMAGE, escape_start, inline, strike_out, write_table
from radiant.notes import Notes
from radiant.numbering import Numbering
from radiant.package import Package, ReadError, find, switch, value
from radiant.styles import Styles
from radiant.symbols import symbol, symbols

OLE = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
"""旧版 Office 文件和有密码的文件的开头"""


def read(data: bytes) -> str:
    """把 docx 读成 Markdown, 内容和人在 Word 里看到的一致

    读不了就抛 ReadError
    """

    if data.startswith(OLE):
        locked = "EncryptedPackage".encode("utf-16-le") in data
        raise ReadError("文件有密码" if locked else "是旧版 Office 格式, 不是 docx")

    try:
        return Reader(Package(ZipFile(BytesIO(data)))).read()
    except BadZipFile as e:
        raise ReadError("不是 docx, 或文件不完整") from e
    except (zlib.error, ParseError, LookupError, ValueError, RecursionError) as e:
        raise ReadError(f"文件损坏: {e}") from e


class Reader:
    """从头到尾读一份文档"""

    def __init__(self, package: Package) -> None:
        self.package = package
        self.styles = Styles(package.part("styles"))
        self.numbering = Numbering(package.part("numbering"), self.styles)
        self.notes = Notes(package)
        self.fields = Fields()
        self.even_pages = switch(package.part("settings"), "evenAndOddHeaders")
        self.margins: list[list[str]] = []
        """写过的页眉页脚"""

    def read(self) -> str:
        """逐节读, 每节前后是它的页眉页脚"""

        document, section = [], []
        for element in _blocks(self.package.body):
            section += self.block(element)
            ending = find(element, "pPr/sectPr")  # 一节的设置写在它最后一段里
            if ending is not None:
                document += self.with_margins(section, ending)
                section = []
        document += self.with_margins(section, self.package.body.find("sectPr"))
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
        lines = []
        for reference in settings.findall(tag):
            if not enabled[reference.get("type", "default")]:
                continue
            content = self.lines(self.package.linked_part(reference.get("id")))
            content = [line for line in content if re.search(r"\w", line)]
            if content not in self.margins:
                self.margins.append(content)
                lines += content
        return lines

    def block(self, element: Element) -> list[str]:
        """正文里的一个段落或表格, 里面的注跟在后面"""

        if element.tag == "p":
            lines = self.paragraph(element, in_body=True)
        else:
            lines = [write_table(self.rows(element))]
        return lines + self.notes.take_nearby()

    def lines(self, parent: Element) -> list[str]:
        """单元格、文本框、注和页眉页脚里的内容: 不分标题, 表格的一行写成普通的一行"""

        lines = []
        for element in _blocks(parent):
            if element.tag == "p":
                lines += self.paragraph(element, in_body=False)
            else:
                lines += [" | ".join(row) for row in self.rows(element)]
        return lines

    def one_line(self, parent: Element) -> str:
        """里面的内容写成一行"""

        return "<br>".join(self.lines(parent))

    def rows(self, table: Element) -> list[list[str]]:
        """表格各行, 合并的格只在左上角写一次, 其余留空"""

        rows = []
        for row in _blocks(table):
            cells = [""] * int(value(row, "trPr/gridBefore") or 0)
            for cell in _blocks(row):
                cells.append("" if _is_covered(cell) else self.one_line(cell))
                cells += [""] * (int(value(cell, "tcPr/gridSpan") or 1) - 1)
            rows.append(cells)
        return rows

    def paragraph(self, paragraph: Element, in_body: bool) -> list[str]:
        """一段一行, 段里的文本框跟在后面"""

        style = self.styles.of(paragraph)
        label = self.numbering.label(paragraph, style)
        text, boxes = self.text(paragraph, style)
        line = inline(label + text)
        if not line:
            return boxes

        if in_body:
            line = line if label else escape_start(line)
            line = self.heading_mark(paragraph, style) + line
        return [line, *boxes]

    def heading_mark(self, paragraph: Element, style: str | None) -> str:
        """标题前面的 #, 不是标题就没有"""

        outline = value(self.styles.find(paragraph, "pPr/outlineLvl", style))
        if outline is None and value(self.styles.inherit(style, "name")) == "Title":
            return "# "  # “标题”样式没有大纲级别, 但看上去就是文档的大标题

        level = int(outline or 9)  # 0 到 8 是标题, 9 是正文
        return "#" * min(level + 1, 6) + " " if level < 9 else ""

    def text(self, paragraph: Element, style: str | None) -> tuple[str, list[str]]:
        """段落里看得见的字, 和不在行内的文本框"""

        text, boxes = "", []
        for run, deleted in _runs(paragraph):
            hidden = self.styles.is_on(run, "vanish", style)
            struck = deleted or self.styles.is_struck(run, style)
            for element in _contents(run):
                shown = ""
                match element.tag:
                    case "fldChar" | "instrText" | "delInstrText":
                        shown = self.fields.read(element)
                    case _ if hidden or self.fields.is_hiding():
                        pass
                    case "txbxContent":
                        boxes += self.lines(element)
                    case "footnoteReference" | "endnoteReference" | "commentReference":
                        text += self.notes.add(element, self.one_line(self.notes.content(element)))
                    case _:
                        shown = _character(element, run)
                text += strike_out(shown) if struck else shown
        return text, boxes


def _blocks(parent: Element) -> Iterator[Element]:
    """依次给出里面的段落、表格、行或格, 不管外面包了几层内容控件"""

    for element in parent:
        if element.tag in ("p", "tbl", "tr", "tc"):
            yield element
        else:
            yield from _blocks(element)


def _runs(parent: Element, deleted: bool = False) -> Iterator[tuple[Element, bool]]:
    """依次给出段落里的 run, 也就是样子相同的一串字, 和它是不是在修订里被删掉"""

    for element in parent:
        match element.tag:
            case "r":
                yield element, deleted
            case "del" | "moveFrom":
                yield from _runs(element, deleted=True)
            case "AlternateContent":  # 同一样东西的新旧两种写法, 只读第一种
                yield from _runs(element[0], deleted)
            case _:
                yield from _runs(element, deleted)


def _contents(parent: Element) -> Iterator[Element]:
    """依次给出 run 里的每个元素, 不进文本框"""

    for element in parent:
        match element.tag:
            case "rPr" | "shapetype":
                pass
            case "AlternateContent":
                yield from _contents(element[0])
            case "txbxContent":
                yield element
            case _:
                yield element
                yield from _contents(element)


def _character(element: Element, run: Element) -> str:
    """一个元素看上去是什么字, 看不见的是空串"""

    match element.tag:
        case "t" | "delText":
            return symbols(_font(run), (element.text or "").replace("\n", " "))
        case "sym":
            return symbol(element.get("font", ""), int(element.get("char", ""), 16))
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


def _font(run: Element) -> str:
    """run 的西文字体, 符号字体设在这里"""

    fonts = find(run, "rPr/rFonts")
    return "" if fonts is None else fonts.get("ascii", "")


def _is_covered(cell: Element) -> bool:
    """是不是被上面的格合并掉了"""

    merge = find(cell, "tcPr/vMerge")
    return merge is not None and merge.get("val") != "restart"
