import posixpath
import re
import zipfile
import zlib
from collections.abc import Iterator
from functools import cache
from io import BytesIO
from typing import NamedTuple
from xml.etree.ElementTree import Element, ParseError

from ._errors import ReadError
from ._formula import STRUCTURES, formula
from ._markdown import BR, IMAGE, NOTE, inline, line_start, struck, table
from ._numbering import Numbering, number
from ._symbols import SYMBOLS
from ._xml import parse, switch, val

PARTS = ("styles", "numbering", "settings", "footnotes", "endnotes", "comments")
"""正文以外要读的部件"""

OLE = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
"""旧版 Office 文件和加密文件的开头"""

SWITCHES = ("strike", "dstrike", "vanish", "caps", "smallCaps")
"""影响看得见什么的字体开关"""

MARKS = {"tab": "\t", "ptab": "\t", "br": BR, "cr": BR, "noBreakHyphen": "-", "pic": IMAGE}
"""代表一个字的元素"""

NOTES = {"footnoteReference": "footnotes", "endnoteReference": "endnotes", "commentReference": "comments"}
"""正文里的引用标记和它所在的部件"""


class Look(NamedTuple):
    """一段字的样子"""

    struck: bool
    """有删除线, 或在修订里被删"""
    hidden: bool
    """隐藏文字"""
    caps: bool
    """显示成大写"""
    font: str | None
    """西文字体, 用来认出符号字体"""


def _flat(parent: Element) -> Iterator[Element]:
    """依次给出段落、表格、行、格, 拆掉包在外面的内容控件等"""

    for el in parent:
        if el.tag in ("p", "tbl", "tr", "tc"):
            yield el
        elif el.tag in ("sdt", "sdtContent", "customXml"):
            yield from _flat(el)


def _form(data: Element) -> str:
    """旧式窗体的复选框和下拉框"""

    if data.find("checkBox") is not None:
        checked = switch(data, "checkBox/checked")
        return "☒" if (switch(data, "checkBox/default") if checked is None else checked) else "☐"
    choices = data.findall("ddList/listEntry")
    return choices[int(val(data, "ddList/result") or 0)].get("val", "") if choices else ""


def _drawn(code: str) -> str:
    """没有结果、直接照代码画出来的域"""

    name, _, rest = code.strip().partition(" ")
    match name.upper():
        case "SYMBOL":
            font = re.search(r'\\f *"?([^"\\]+)', rest)
            return chr(int(rest.split()[0], 0)).translate(SYMBOLS.get(font[1].strip(), {}) if font else {})
        case "MACROBUTTON" | "GOTOBUTTON":
            return rest.strip().partition(" ")[2]
        case "EQ":
            circled = re.match(r"\\o\\ac\(○,(\d+)\)", rest.strip())
            if circled:
                return number(int(circled[1]), "decimalEnclosedCircle")
            args = re.sub(r'\\\* *("[^"]*"|\S+)|\\[a-z]+ *\d*', "", rest)
            return ("/" if "\\f" in rest else "").join(re.findall(r"[^(),;\s]+", args))
    return ""


class Document:
    """一份 docx"""

    def __init__(self, archive: zipfile.ZipFile) -> None:
        self.archive = archive
        main = next((path for kind, path in self.links("").values() if kind == "officeDocument"), "")
        body = parse(archive.read(main)).find("body") if main else None
        if body is None:
            raise ReadError("不是 Word 文档: 压缩包里没有 Word 正文")

        self.body = body
        self.targets = self.links(main)
        parts = dict.fromkeys(PARTS, Element("empty"))
        parts |= {kind: parse(archive.read(path)) for kind, path in self.targets.values() if kind in PARTS}
        self.styles = {style.get("styleId"): style for style in parts["styles"].findall("style")}
        self.default_style = next(
            (key for key, s in self.styles.items() if s.get("type") == "paragraph" and s.get("default") in ("1", "true")), None
        )
        self.style_value = cache(self.style_value)
        self.style_switches = cache(self.style_switches)
        # 修订前后各数各的编号, 删掉的段只占旧编号, 新增的段只占新编号
        self.old, self.new = (Numbering(parts["numbering"], self.style_value) for _ in range(2))
        self.notes = {kind: {note.get("id"): note for note in parts[kind]} for kind in NOTES.values()}
        self.note_lines: dict[str, list[str]] = {kind: [] for kind in NOTES.values()}
        self.note_count = dict.fromkeys(NOTES.values(), 0)
        self.in_margin = False
        self.even_pages = switch(parts["settings"], "evenAndOddHeaders")
        self.margins: dict[str, dict[str, list[str]]] = {"header": {}, "footer": {}}
        """当前每种页面上的页眉和页脚"""
        self.fields: list[str] = []
        """还没结束的域: 正在读代码时是代码, 读到可见的结果后是空串"""
        self.run_in = ""
        """上一段的段落标记看不见, 要和下一段连成一行"""

    def links(self, path: str) -> dict[str | None, tuple[str, str]]:
        """某个部件引用的其他部件: 编号 -> (类型, 路径)"""

        folder, name = posixpath.split(path)
        rels = posixpath.join(folder, "_rels", name + ".rels")
        if rels not in self.archive.namelist():
            return {}
        return {
            link.get("Id"): (
                link.get("Type", "").rpartition("/")[2],
                posixpath.normpath(posixpath.join("/", folder, link.get("Target", ""))).lstrip("/"),
            )
            for link in parse(self.archive.read(rels))
            if link.get("TargetMode") != "External"
        }

    def style_value(self, style: str | None, path: str) -> str | None:
        """样式里某个属性的值, 沿继承链找"""

        for _ in self.styles:  # 继承链可能成环
            if style not in self.styles:
                break
            found = self.styles[style].find(path)
            if found is not None:
                return found.get("val", "1")
            style = val(self.styles[style], "basedOn")
        return None

    def style_switches(self, style: str | None, run_style: str | None) -> frozenset[str]:
        """样式打开了哪些开关, 段落样式和字符样式都打开时互相抵消"""

        off = (None, "0", "false", "off")
        return frozenset(
            name
            for name in SWITCHES
            if (self.style_value(style, "rPr/" + name) in off) != (self.style_value(run_style, "rPr/" + name) in off)
        )

    def look(self, rpr: Element | None, style: str | None, deleted: bool = False) -> Look:
        on = self.style_switches(style, val(rpr, "rStyle"))
        font = None
        for el in () if rpr is None else rpr:
            if el.tag in SWITCHES:
                on = on | {el.tag} if switch(el, ".") else on - {el.tag}
            elif el.tag == "rFonts":
                font = el.get("ascii")
        return Look(deleted or "strike" in on or "dstrike" in on, "vanish" in on, "caps" in on or "smallCaps" in on, font)

    def varies(self, code: str) -> bool:
        """页眉页脚里的页码和章节名每页不同, 存下来的只是某一页的"""

        return self.in_margin and re.match(r"\s*(PAGE|STYLEREF)\b", code, re.IGNORECASE) is not None

    def field(self, el: Element) -> str:
        """域的开始、分隔和结束, 返回不靠结果就能看到的字"""

        piece = ""
        match el.get("fldCharType"):
            case "begin":
                data = el.find("ffData")
                piece = "" if data is None or any(self.fields) else _form(data)
                self.fields.append(" ")
            case "separate" if not self.varies(self.fields[-1]):
                self.fields[-1] = ""
            case "end" if self.fields:
                piece = _drawn(self.fields.pop())
        return piece

    def text(self, parent: Element, style: str | None, look: Look, boxes: list[str]) -> str:
        """看得见的字。文本框和图表里的字不在行内, 放进 boxes"""

        def read(el: Element, look: Look = look) -> str:
            return self.text(el, style, look, boxes)

        def show(piece: str) -> str:
            return struck(piece) if look.struck else piece

        out = ""
        for el in parent:
            visible = not look.hidden and not any(self.fields)
            match el.tag:
                case "pPr" | "rPr" | "formulas":
                    pass
                case "r":
                    out += read(el, self.look(el.find("rPr"), style, look.struck))
                case "del" | "moveFrom":
                    out += read(el, look._replace(struck=True))
                case "AlternateContent":
                    out += read(el[0])
                case "fldChar":
                    out += show(self.field(el))
                case "instrText" | "delInstrText":
                    self.fields[-1] += el.text or ""
                case "fldSimple" if self.varies(el.get("instr", "")):
                    pass
                case "t" | "delText" if visible:
                    piece = (el.text or "") if el.get("space") == "preserve" else (el.text or "").strip()
                    piece = piece.replace("\n", " ").translate(SYMBOLS.get(look.font or "", {}))
                    out += show(piece.upper() if look.caps else piece)
                case "sym" if visible:
                    out += show(chr(int(el.get("char", ""), 16)).translate(SYMBOLS.get(el.get("font", ""), {})))
                case tag if tag in MARKS and visible:
                    out += show(MARKS[tag])
                case "imagedata" if visible and el.get("id"):
                    out += show(IMAGE)
                case "textpath" if visible:
                    boxes.append(inline(show(el.get("string", ""))))
                case "chart" | "relIds" if visible:
                    out += show(IMAGE)
                    boxes += self.graphic(el.get("id") or el.get("dm"))
                case tag if tag in NOTES and visible:
                    out += self.note(NOTES[tag], el)
                case tag if tag in STRUCTURES:
                    out += formula(el, read)
                case "ruby":
                    above, base = (read(part) for part in el if part.tag in ("rt", "rubyBase"))
                    out += f"{base}({above})"
                case "txbxContent":
                    boxes += self.blocks(el) if visible else []
                case _:
                    out += read(el)
        return out

    def graphic(self, link: str | None) -> list[str]:
        """图表和智能图形里的字"""

        root = parse(self.archive.read(self.targets[link][1]))
        texts = ["".join(t.text or "" for t in p.iter("t")) for p in root.iter("p")]
        texts += [v.text or "" for path in (".//ser/tx", ".//ser[1]/cat") for el in root.iterfind(path) for v in el.iter("v")]
        return [inline(BR.join(text for text in texts if text))]

    def note(self, kind: str, ref: Element) -> str:
        """登记一条脚注、尾注或批注, 返回正文里的引用标记"""

        note = self.notes[kind][ref.get("id")]
        text = "<br>".join(self.blocks(note))
        if ref.get("customMarkFollows"):
            # 作者自己写了标记, 正文和注里都已经有了, 也不占编号
            self.note_lines[kind].append(text)
            return ""

        self.note_count[kind] += 1
        n = self.note_count[kind]
        label = {"footnotes": str(n), "endnotes": number(n, "lowerRoman"), "comments": f"批注{n}"}[kind]
        author = f"{note.get('author')}：" if kind == "comments" else ""
        self.note_lines[kind].append(f"[^{label}]: {author}{text}")
        return NOTE + label + "]"

    def take_notes(self, *kinds: str) -> list[str]:
        lines = [line for kind in kinds for line in self.note_lines[kind]]
        for kind in kinds:
            self.note_lines[kind].clear()
        return lines

    def label(self, ppr: Element | None, style: str | None) -> str:
        """自动编号"""

        def position(ppr: Element | None) -> tuple[str | None, int]:
            num_id, ilvl = (val(ppr, f"numPr/{x}") or self.style_value(style, f"pPr/numPr/{x}") for x in ("numId", "ilvl"))
            return num_id, int(ilvl or 0)

        mark = None if ppr is None else ppr.find("rPr")
        changes = set() if mark is None else {el.tag for el in mark}
        before = None if ppr is None else ppr.find("pPrChange/pPr")
        old = "" if changes & {"ins", "moveTo"} else self.old.next(*position(ppr if before is None else before))
        new = "" if changes & {"del", "moveFrom"} else self.new.next(*position(ppr))
        if old != new:
            return struck(old) + new
        return struck(new) if new and self.look(mark, style).struck else new

    def paragraph(self, p: Element, top: bool) -> list[str]:
        """一段一行, 段里的文本框跟在后面"""

        ppr = p.find("pPr")
        style = val(ppr, "pStyle") or self.default_style
        boxes: list[str] = []
        label = self.label(ppr, style)
        text = self.text(p, style, Look(False, False, False, None), boxes)

        # 隐藏的段落标记和首字下沉: 看上去和下一段是同一行
        if self.run_in:
            label, text, self.run_in = "", self.run_in + text, ""
        frame = None if ppr is None else ppr.find("framePr")
        if (frame is not None and frame.get("dropCap")) or self.look(None if ppr is None else ppr.find("rPr"), style).hidden:
            self.run_in = label + text if text else ""
            return boxes

        text = inline(label + text) if label else line_start(inline(text)) if top else inline(text)
        # “标题”样式没有大纲级别, 但看上去就是文档的大标题
        default = "0" if self.style_value(style, "name") == "Title" else "9"
        outline = int(val(ppr, "outlineLvl") or self.style_value(style, "pPr/outlineLvl") or default)
        if top and text and outline < 9:
            text = "#" * min(outline + 1, 6) + " " + text
        return [text, *boxes] if text else boxes

    def rows(self, tbl: Element) -> list[list[str]]:
        """表格各行, 合并的格只在左上角写一次"""

        rows = []
        for tr in _flat(tbl):
            if switch(tr, "trPr/hidden"):
                continue
            row = [""] * int(val(tr, "trPr/gridBefore") or 0)
            for tc in _flat(tr):
                merge = tc.find("tcPr/vMerge")
                covered = merge is not None and merge.get("val") != "restart"
                row += ["" if covered else "<br>".join(self.blocks(tc))]
                row += [""] * (int(val(tc, "tcPr/gridSpan") or 1) - 1)
            rows.append(row)
        return rows

    def blocks(self, parent: Element, top: bool = False) -> list[str]:
        """段落和表格。不在顶层时没有标题和表格的写法, 嵌套表格一行写成一行"""

        out = []
        for el in _flat(parent):
            if el.tag == "p":
                out += self.paragraph(el, top)
            elif rows := self.rows(el):
                out += [table(rows)] if top else [" | ".join(filter(None, row)) for row in rows if any(row)]
            if top:
                out += self.take_notes("footnotes", "comments")
        return out

    def margin(self, sect: Element | None, kind: str) -> list[str]:
        """一节的页眉或页脚, 和正在用的相同就不重复"""

        out = []
        current = self.margins[kind]
        for ref in [] if sect is None else sect.findall(kind + "Reference"):
            page = ref.get("type", "default")
            if (page == "first" and not switch(sect, "titlePg")) or (page == "even" and not self.even_pages):
                continue
            self.in_margin = True
            blocks = self.blocks(parse(self.archive.read(self.targets[ref.get("id")][1])))
            self.in_margin = False
            lines = [line for line in blocks if re.search(r"\w", line)]
            if lines not in current.values():
                out += lines
            current[page] = lines
        return out

    def read(self) -> str:
        out: list[str] = []
        section = Element("section")
        blocks = list(_flat(self.body))
        for el in blocks:
            section.append(el)
            sect = self.body.find("sectPr") if el is blocks[-1] else el.find("pPr/sectPr")
            if sect is not None or el is blocks[-1]:
                out += [*self.margin(sect, "header"), *self.blocks(section, top=True), *self.margin(sect, "footer")]
                section.clear()
        return "\n\n".join([*out, *self.take_notes("endnotes")]) + "\n"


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
    except KeyError as e:
        raise ReadError(f"文件损坏, 引用的内容不存在: {e}") from e
    except (zlib.error, ParseError) as e:
        raise ReadError(f"文件损坏: {e}") from e
