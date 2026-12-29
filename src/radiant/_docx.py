import posixpath
import re
import zipfile
import zlib
from collections import Counter
from collections.abc import Iterator
from functools import cache
from io import BytesIO
from xml.etree.ElementTree import Element, ParseError

from ._markdown import BR, IMAGE, NOTE, inline, line_start, struck, table
from ._numbering import Numbering, roman
from ._xml import parse, switch, val

OLE = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
"""旧版 Office 文件和加密文件的开头"""

PARTS = ("styles", "numbering", "settings", "footnotes", "endnotes", "comments")
"""正文以外要读的部件"""

SYMBOLS = {
    font: dict.fromkeys(range(0xF021, 0xF100), IMAGE)
    | {int(code + glyph[:2], 16): glyph[2] for glyph in glyphs.split() for code in ("00", "F0")}
    for font, glyphs in {
        "Wingdings": "A8☐ 6F☐ FE☑ FD☒ 78☒ FC✓ FB✗ 6C● 6E■ 75◆ E0→",
        "Wingdings 2": "A3☐ 52☑ 51☒ 53☒ 54☒ 50✓ 4F✗",
        "Symbol": "A3≤ B3≥ B1± B4× B8÷ B9≠ BB≈ B0°",
    }.items()
}
"""符号字体里常见的字形, 其余的当图片。同一个字形的编码写成 00A8 和 F0A8 都有"""

CODE_ONLY = re.compile(r"\s*(EQ|SYMBOL|MACROBUTTON|GOTOBUTTON|FORMDROPDOWN)\b", re.IGNORECASE)
"""看得见但没有存下结果的老式域, 原样写出代码, 免得内容消失"""

PAGE = re.compile(r"\s*PAGE\b", re.IGNORECASE)
"""页码域, 每页不同, 存下来的只是某一页的, 不写"""


class ReadError(Exception):
    """文件读不了, 消息说明原因"""


def _flat(parent: Element) -> Iterator[Element]:
    """依次给出段落、表格、行、格, 不管外面包了几层内容控件"""

    for el in parent:
        if el.tag in ("p", "tbl", "tr", "tc"):
            yield el
        else:
            yield from _flat(el)


class Document:
    """一份 docx"""

    def __init__(self, archive: zipfile.ZipFile) -> None:
        self.archive = archive
        main = next((path for kind, path in self.links("").values() if kind == "officeDocument"), "")
        root = parse(archive.read(main))
        if root.tag != "document":
            raise ReadError("不是 Word 文档")

        self.body = root[-1]
        self.targets = self.links(main)
        parts = dict.fromkeys(PARTS, Element("empty"))
        parts |= {kind: parse(archive.read(path)) for kind, path in self.targets.values() if kind in PARTS}
        self.styles = {style.get("styleId"): style for style in parts["styles"].findall("style")}
        self.default_style = next(
            (s.get("styleId") for s in parts["styles"].findall("style[@type='paragraph'][@default='1']")), None
        )
        self.style_prop = cache(self.style_prop)
        self.even_pages = switch(parts["settings"], "evenAndOddHeaders")

        # 修订前后各数各的编号: 删掉的段只占旧编号, 新增的段只占新编号
        self.old, self.new = (Numbering(parts["numbering"], self.style_prop) for _ in range(2))

        self.notes = {kind: {note.get("id"): note for note in parts[kind]} for kind in ("footnotes", "endnotes", "comments")}
        self.note_count: Counter[str] = Counter()
        self.block_notes: list[str] = []
        """脚注和批注, 写在所在的段落或表格后面"""
        self.end_notes: list[str] = []
        """尾注, 写在文末"""

        self.fields: list[str] = []
        """还没结束的域: 正在读代码时是代码, 读到看得见的结果后是空串"""
        self.margins: list[list[str]] = []
        """写过的页眉页脚"""

    def links(self, path: str) -> dict[str | None, tuple[str, str]]:
        """某个部件引用的其他部件: 编号 -> (类型, 路径)"""

        folder, name = posixpath.split(path)
        return {
            link.get("Id"): (
                link.get("Type", "").rpartition("/")[2],
                posixpath.normpath(posixpath.join("/", folder, link.get("Target", ""))).lstrip("/"),
            )
            for link in parse(self.archive.read(posixpath.join(folder, "_rels", name + ".rels")))
        }

    def style_prop(self, style: str | None, path: str) -> Element | None:
        """样式里的属性, 自己没有就看继承的样式"""

        if style not in self.styles:
            return None
        found = self.styles[style].find(path)
        return found if found is not None else self.style_prop(val(self.styles[style], "basedOn"), path)

    def prop(self, el: Element, path: str, *styles: str | None) -> Element | None:
        """段落或文字的属性, 自己没有就依次看各个样式"""

        found = el.find(path)
        for style in styles:
            found = found if found is not None else self.style_prop(style, path)
        return found

    def on(self, el: Element, name: str, style: str | None) -> bool:
        return switch(self.prop(el, "rPr/" + name, val(el, "rPr/rStyle"), style))

    def struck(self, el: Element, style: str | None) -> bool:
        return self.on(el, "strike", style) or self.on(el, "dstrike", style)

    def field(self, el: Element) -> str:
        """域的开始、分隔或结束。复选框没有结果, 勾没勾写在开始处"""

        match el.get("fldCharType"):
            case "begin":
                self.fields.append(" ")
                box = el.find("ffData/checkBox")
                if box is not None:
                    return "☒" if switch(box, "default" if box.find("checked") is None else "checked") else "☐"
            case "separate" if not PAGE.match(self.fields[-1]):
                self.fields[-1] = ""
            case "end":
                code = self.fields.pop()
                return code.strip() if CODE_ONLY.match(code) else ""
        return ""

    def text(self, parent: Element, style: str | None, boxes: list[str], deleted: bool = False, hidden: bool = False) -> str:
        """看得见的字, 作废的带上删除线。文本框不在行内, 放进 boxes"""

        out = ""
        for el in parent:
            visible = not hidden and not any(self.fields)
            piece = ""
            match el.tag:
                case "pPr" | "rPr" | "shapetype":
                    pass
                case "r":
                    out += self.text(el, style, boxes, deleted or self.struck(el, style), self.on(el, "vanish", style))
                case "del" | "moveFrom":
                    out += self.text(el, style, boxes, True, hidden)
                case "AlternateContent":
                    # 同一个图形的新旧两种写法, 只读第一种
                    out += self.text(el[0], style, boxes, deleted, hidden)
                case "txbxContent":
                    boxes += self.blocks(el) if visible else []
                case "fldChar":
                    piece = self.field(el)
                case "instrText" | "delInstrText":
                    self.fields[-1] += el.text or ""
                case "t" | "delText" if visible:
                    font = parent.find("rPr/rFonts")
                    glyphs = SYMBOLS.get(font.get("ascii", ""), {}) if font is not None else {}
                    piece = (el.text or "").replace("\n", " ").translate(glyphs)
                case "tab" | "ptab" if visible:
                    piece = "\t"
                case "br" | "cr" if visible:
                    piece = BR
                case "noBreakHyphen" if visible:
                    piece = "-"
                case "sym" if visible:
                    piece = SYMBOLS.get(el.get("font", ""), {}).get(int(el.get("char", ""), 16), IMAGE)
                case "pic" | "chart" | "relIds" | "textpath" if visible:
                    # relIds 是智能图形, textpath 是艺术字
                    piece = IMAGE
                case "imagedata" if visible and el.get("id"):
                    piece = IMAGE
                case "footnoteReference" | "endnoteReference" | "commentReference" if visible:
                    out += self.note(el.tag.replace("Reference", "s"), el.get("id"))
                case _:
                    out += self.text(el, style, boxes, deleted, hidden)
            out += struck(piece) if deleted and piece else piece
        return out

    def note(self, kind: str, note_id: str | None) -> str:
        """登记一条脚注、尾注或批注, 返回正文里的引用标记"""

        self.note_count[kind] += 1
        n = self.note_count[kind]
        note = self.notes[kind][note_id]
        label = {"footnotes": str(n), "endnotes": roman(n).lower(), "comments": f"批注{n}"}[kind]
        author = f"{note.get('author')}：" if kind == "comments" else ""
        line = f"[^{label}]: {author}" + "<br>".join(self.blocks(note))
        (self.end_notes if kind == "endnotes" else self.block_notes).append(line)
        return NOTE + label + "]"

    def label(self, p: Element, style: str | None) -> str:
        """自动编号。修订改变了编号时, 旧的划掉, 新的跟在后面"""

        list_id = val(self.prop(p, "pPr/numPr/numId", style))
        depth = int(val(self.prop(p, "pPr/numPr/ilvl", style)) or 0)
        changes = {el.tag for el in p.iterfind("pPr/rPr/*")}
        old = "" if changes & {"ins", "moveTo"} else self.old.next(list_id, depth)
        new = "" if changes & {"del", "moveFrom"} else self.new.next(list_id, depth)
        if old != new:
            return struck(old) + new
        # 段落标记的格式就是编号的格式
        return struck(new) if new and self.struck(p[0], style) else new

    def paragraph(self, p: Element, top: bool) -> list[str]:
        """一段一行, 段里的文本框跟在后面"""

        style = val(p, "pPr/pStyle") or self.default_style
        boxes: list[str] = []
        label = self.label(p, style)
        text = inline(label + self.text(p, style, boxes))
        if top and text:
            text = text if label else line_start(text)
            # “标题”样式没有大纲级别, 但看上去就是文档的大标题
            title = val(self.style_prop(style, "name")) == "Title"
            outline = int(val(self.prop(p, "pPr/outlineLvl", style)) or (0 if title else 9))
            text = "#" * min(outline + 1, 6) + " " + text if outline < 9 else text
        return [text, *boxes] if text else boxes

    def rows(self, tbl: Element) -> list[list[str]]:
        """表格各行, 合并的格只在左上角写一次"""

        rows = []
        for tr in _flat(tbl):
            row = [""] * int(val(tr, "trPr/gridBefore") or 0)
            for tc in _flat(tr):
                merge = tc.find("tcPr/vMerge")
                covered = merge is not None and merge.get("val") != "restart"
                row.append("" if covered else "<br>".join(self.blocks(tc)))
                row += [""] * (int(val(tc, "tcPr/gridSpan") or 1) - 1)
            rows.append(row)
        return rows

    def block(self, el: Element, top: bool) -> list[str]:
        """一个段落或表格。不在正文顶层时, 标题和表格都写成普通的行"""

        if el.tag == "p":
            lines = self.paragraph(el, top)
        else:
            lines = [table(self.rows(el))] if top else [" | ".join(row) for row in self.rows(el)]
        if top:
            lines += self.block_notes
            self.block_notes.clear()
        return lines

    def blocks(self, parent: Element) -> list[str]:
        return [line for el in _flat(parent) for line in self.block(el, top=False)]

    def margin(self, sect: Element | None, kind: str) -> list[str]:
        """一节的页眉或页脚, 写过的不重复, 只有页码的不写"""

        out = []
        for ref in [] if sect is None else sect.findall(kind + "Reference"):
            page = ref.get("type")
            if (page == "first" and not switch(sect, "titlePg")) or (page == "even" and not self.even_pages):
                continue
            lines = self.blocks(parse(self.archive.read(self.targets[ref.get("id")][1])))
            lines = [line for line in lines if re.search(r"\w", line)]
            if lines not in self.margins:
                self.margins.append(lines)
                out += lines
        return out

    def read(self) -> str:
        out: list[str] = []
        section: list[str] = []
        for el in _flat(self.body):
            section += self.block(el, top=True)
            sect = el.find("pPr/sectPr")
            if sect is not None:
                out += [*self.margin(sect, "header"), *section, *self.margin(sect, "footer")]
                section = []
        sect = self.body.find("sectPr")
        out += [*self.margin(sect, "header"), *section, *self.margin(sect, "footer"), *self.end_notes]
        return "\n\n".join(out) + "\n"


def read(data: bytes) -> str:
    """把 docx 读成 Markdown, 内容和人在 Word 里看到的一致

    读不了就抛 ReadError
    """

    if data.startswith(OLE):
        locked = "EncryptedPackage".encode("utf-16-le") in data
        raise ReadError("文件有密码" if locked else "是旧版 Office 格式, 不是 docx")
    try:
        return Document(zipfile.ZipFile(BytesIO(data))).read()
    except zipfile.BadZipFile as e:
        raise ReadError("不是 docx, 或文件不完整") from e
    except (zlib.error, ParseError, LookupError, ValueError, RecursionError) as e:
        raise ReadError(f"文件损坏: {e}") from e
