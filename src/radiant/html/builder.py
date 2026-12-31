import re
from collections.abc import Callable, Container
from dataclasses import dataclass, replace
from html.parser import HTMLParser
from xml.etree.ElementTree import Element, SubElement

from radiant.doc.story import add_form
from radiant.html.css import Settings, Sheet, names, plain, read_settings
from radiant.html.lists import Lists
from radiant.html.tables import Table

VOID = {"area", "base", "br", "col", "embed", "frame", "hr", "img", "input", "link", "meta", "param", "source", "wbr"}
"""没有内容也没有结尾的标签"""

HEADINGS = {f"h{n}": str(n - 1) for n in range(1, 7)}
"""标题标签和它的大纲级别"""

BLOCKS = {
    *HEADINGS,
    *("p", "div", "ul", "ol", "li", "dl", "dt", "dd", "dir", "menu", "table", "caption", "tr", "td", "th", "hr"),
    *("blockquote", "center", "address", "pre", "form", "body"),
}
"""自成一段的标签。HTML 5 新加的 Word 不认识, 都当行内的"""

UNSEEN = {"title", "style", "script", "object", "applet", "rp", "xml"}
"""里面的字看不见的标签"""

STRUCK = {"s", "strike", "del"}
"""带删除线的标签"""

CELLS = {"td", "th", "caption"}
ROWS = {"tr", *CELLS}
"""表格里的标签, 没写结尾时到下一个同类的开始为止"""

WALLS = {"table", "v:textbox", *CELLS}
"""里面自成一体, 里外的标签互不影响"""

MARGINS = {"header", "footer"}
"""页眉页脚, 在正文里写了也照样看得见"""

NOTES = {"footnote": "footnotes", "endnote": "endnotes", "comment": "comments"}
"""几种注归到哪个部件"""

FIELD_MARKS = {"field-begin": "begin", "field-separator": "separate", "field-end": "end"}

FORM_HEAD = b"\0\0\0\0\6\0"
"""表单域的数据在 .doc 里前面还有这么多, 说明自己有多长"""

SPACES = re.compile(r"[ \t\r\n\f]+")

LETTERS = str.maketrans({"\xad": None, "\u2011": "-", "\r": None})
"""可以在这里断行的记号平时看不见, 不断行的连字符就是连字符"""

COLUMNS = 63
"""Word 的表格最多这么多列"""


@dataclass(frozen=True)
class Look:
    """字的样子"""

    hidden: bool = False
    struck: bool = False
    font: str = ""
    is_symbol: bool = False
    """是符号字体里的图形, 不是字"""
    revision: str = ""
    """修订: ins 是新增的, del 是删掉的"""


@dataclass(frozen=True)
class Open:
    """一个还没结束的标签, 除了名字都从外面继承"""

    tag: str
    place: Element | Table
    """段落放在哪里"""
    names: list[str]
    look: Look = Look()
    block: Look = Look()
    """整段的样子, 编号跟着它"""
    level: str = ""
    """大纲级别"""
    numbered: str = ""
    """所在的列表"""
    spaces: str = ""
    """连续的空白怎么办: 空的是合成一个, pre 照原样, run 是 Word 写成硬空格的普通空格"""
    shape: Element | None = None
    """所在的图形"""
    in_note: bool = False
    is_frame: bool = False
    unseen: bool = False
    finish: Callable[[], None] | None = None
    """结束时要做的事"""


class Builder(HTMLParser):
    """把网页写成 docx 那样的段落和表格"""

    def __init__(self, sheet: Sheet, lists: Lists, has_body: bool) -> None:
        super().__init__()
        self.has_body = has_body
        """有没有写 body 标签, 没写也能看"""
        self.is_over = False
        """整个网页已经结束, 后面再接一个网页也看不见"""
        self.sheet = sheet
        self.lists = lists
        self.body = Element("body")
        self.opens = [Open("", self.body, [])]
        self.paragraph: Element | None = None
        """正在写的段落, 没有就是还没有字"""
        self.after_space = True
        """前面是空白或段首, 再来的空白不写"""
        self.label: tuple[str, str] | None = None
        """还没写出来的编号: 列表和第几级, 跟着下一段"""
        self.fields: list[Element] = []
        """还没结束的各层域的开头, 读完代码的有 done"""
        self.notes = {kind: Element(kind) for kind in NOTES.values()}
        self.references: list[Element] = []
        self.margins: dict[str, Element] = {}
        """页眉页脚, 按编号找"""
        self.pages: list[tuple[int, Settings]] = []
        """每一节从正文的第几个元素开始, 和它的页面设置"""

    @property
    def top(self) -> Open:
        """最里面的标签"""

        return self.opens[-1]

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attributes = {name: value or "" for name, value in reversed(attrs)}  # 写了两遍的, 前面的算数
        if self.top.unseen and (tag != "body" or self.is_over):
            if tag not in VOID:
                self.opens.append(replace(self.top, tag=tag, finish=None))
            return

        if "v:shape" in attributes:  # 文本框里的字也可以写在图形外面, 用 div 指明是哪个图形
            tag = "v:textbox"
        if tag in BLOCKS:
            self.end({"p"}, WALLS)
        if tag == "li":
            self.end({"li"}, {"ul", "ol", *WALLS})
        elif tag in ROWS:
            while self.end(CELLS if tag in CELLS else ROWS, {"table"}):
                pass
            if not isinstance(self.top.place, Table):  # 不在表格里, 当它不存在
                return
        if tag in BLOCKS:
            self.paragraph = None

        around = [outer.names for outer in self.opens]
        called = names(tag, attributes)
        settings = self.sheet.settings(called, around) | read_settings(attributes.get("style", ""))
        if tag in VOID:
            self.add_void(tag, attributes, settings)
            return
        self.opens.append(replace(self.top, tag=tag, names=called, finish=None, look=self.look(tag, attributes, settings)))
        if tag in BLOCKS:
            self.start_block(tag, attributes, settings)
        elif tag.startswith("v:"):
            self.start_shape(tag, attributes)
        else:
            self.start_inline(tag, attributes, settings)

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.handle_starttag(tag, attrs)
        if ":" in tag:  # 只有带前缀的能这样结束, <p/> 就是 <p>
            self.handle_endtag(tag)

    def handle_endtag(self, tag: str) -> None:
        tags = {tag, "v:textbox"} if tag == "div" else {tag}
        found = self.end(tags, {"table"} if tag in ROWS else set() if tag in ("table", "body", "html") else WALLS - tags)
        if tag in BLOCKS and (found or tag not in ROWS) and not self.top.unseen:
            self.paragraph = None
        if tag in ("body", "html") or tag == "head" and self.has_body:  # 从这里到下一个 body, 写了什么都看不见
            self.change(unseen=self.top.tag != "body")
            self.is_over |= tag == "html" and all(outer.tag != "html" for outer in self.opens)

    def end(self, tags: Container[str], walls: Container[str]) -> bool:
        """结束最近的一个标签和它里面的, 不越过 walls"""

        for n in range(len(self.opens) - 1, 0, -1):
            tag = self.opens[n].tag
            if tag in tags:
                inside = self.opens[n + 1 :]
                self.leave(n)
                if tag == "p":  # 跨段的删除线到了下一段还在
                    for inner in inside:
                        if inner.tag in STRUCK:
                            self.opens.append(replace(self.top, tag=inner.tag, look=replace(self.top.look, struck=True)))
                return True
            if tag in walls:
                break
        return False

    def close(self) -> None:
        """读完了, 没写结尾的都到此为止"""

        super().close()
        self.leave(1)

    def leave(self, depth: int) -> None:
        """离开更深的标签"""

        while len(self.opens) > depth:
            left = self.opens.pop()
            if left.finish:
                left.finish()

    def look(self, tag: str, attributes: dict[str, str], settings: Settings) -> Look:
        """标签里面的字的样子"""

        look = self.top.look
        decoration = settings.get("text-decoration", "").lower()
        if tag in STRUCK or "line-through" in decoration:
            look = replace(look, struck=True)
        elif decoration.startswith("none"):
            look = replace(look, struck=False)

        if tag in ("ins", "del"):
            look = replace(look, revision=tag)

        if "display" in settings:
            look = replace(look, hidden=settings["display"].lower().startswith("none"))
        if "mso-hide" in settings:  # screen 是只在网页里隐藏
            look = replace(look, hidden=look.hidden and settings["mso-hide"] != "screen" or settings["mso-hide"] == "all")

        if settings.get("mso-char-type") == "symbol":
            return replace(look, is_symbol=True, font=plain(settings.get("mso-symbol-font-family", look.font)))
        font = settings.get("mso-ascii-font-family") or settings.get("font-family") or attributes.get("face")
        return replace(look, font=plain(font.split(",")[0].strip())) if font else look

    def start_block(self, tag: str, attributes: dict[str, str], settings: Settings) -> None:
        """自成一段的标签"""

        level = HEADINGS.get(tag, self.top.level)
        outline = settings.get("mso-outline-level", "")
        if tag not in HEADINGS and outline:
            level = str(int(outline) - 1) if outline.isdecimal() else ""
        elif attributes.get("class") == "MsoTitle":  # “标题”样式, 没有大纲级别
            level = "0"
        self.change(level=level, block=self.top.look, shape=None, is_frame=False, unseen=False)
        if tag == "pre" or settings.get("white-space") == "pre":
            self.change(spaces="pre")

        place = self.top.place
        if tag == "table" and self.opens[-2].is_frame:  # 图文框外面套的表格, 只给浏览器定位用
            pass
        elif tag == "table":
            self.write_label()
            table = Table(self.container())
            self.change(place=table, finish=table.finish)
        elif tag == "tr" and isinstance(place, Table):
            place.start_row()
        elif tag in CELLS and isinstance(place, Table):
            columns, rows = (max(min(to_number(attributes.get(name, "")), COLUMNS), 1) for name in ("colspan", "rowspan"))
            if tag == "caption":
                place.rows.append([])
                columns = 0
            self.change(place=place.start_cell(columns, rows))
        elif tag in ("ol", "ul"):
            format = attributes.get("type") or settings.get("list-style-type", "")
            self.change(numbered=self.lists.add_html(tag, format, attributes.get("start", "")))

        if "mso-list" in settings:
            self.start_item(self.lists.find_word(settings["mso-list"]))
        elif tag == "li":
            self.start_item((self.item_list(attributes.get("value", "")), "0"))

        kind = settings.get("mso-element", "")
        if kind in MARGINS and "id" in attributes:
            margin = self.margins[attributes["id"]] = SubElement(self.container(), "margin")
            self.change(place=margin)
        elif kind in NOTES:
            notes = self.notes[NOTES[kind]]
            self.change(place=SubElement(notes, "note", id=attributes.get("id", str(len(notes))), author=""), in_note=True)
        elif kind.startswith(("frame", "dropcap")):
            self.change(is_frame=True)
        elif "page" in settings and place is self.body:
            self.pages.append((len(self.body), self.sheet.special.get(f"@page {settings['page']}", {})))

    def item_list(self, value: str) -> str:
        """li 所在的列表, value 是它改从几开始数。没有写在列表里的画成圆点"""

        numbered = self.top.numbered or self.lists.add_html("ul", "", "")
        if value.isdecimal():
            numbered = self.lists.restart(numbered, value)
            for n, outer in enumerate(self.opens):
                if outer.numbered == self.top.numbered:
                    self.opens[n] = replace(outer, numbered=numbered)
        return numbered

    def start_item(self, label: tuple[str, str] | None) -> None:
        """有编号的一项, 编号写在里面的第一段前面"""

        self.write_label()
        if not self.top.look.hidden:
            self.label = label
            self.change(finish=self.write_label)

    def write_label(self) -> None:
        """后面没有字的编号单独成一段"""

        if self.label:
            self.start_paragraph()

    def start_inline(self, tag: str, attributes: dict[str, str], settings: Settings) -> None:
        """行内的标签, Word 的很多东西写成带 mso- 的 span"""

        element = settings.get("mso-element", "")
        special = settings.get("mso-special-character", "")
        if tag in UNSEEN or special or settings.get("mso-list", "").lower() == "ignore":
            self.change(unseen=True)

        if tag == "o:p" and self.paragraph is not None:  # 总在段尾, 它的样子就是段落标记的, 编号跟着它
            set_look(self.paragraph[0], self.top.look)
        if special == "comment" and not self.top.in_note:
            self.refer("commentReference", str(sum(mark.tag == "commentReference" for mark in self.references)))
        for name in ("footnote", "endnote"):
            if f"mso-{name}-id" in settings and not self.top.in_note:
                self.refer(f"{name}Reference", settings[f"mso-{name}-id"])
        if "mso-comment-author" in settings and len(self.notes["comments"]):
            self.notes["comments"][-1].set("author", plain(settings["mso-comment-author"]))

        if element in FIELD_MARKS:
            self.add_field_mark(FIELD_MARKS[element])
        elif "mso-field-code" in settings:
            self.add_field_mark("begin")
            SubElement(self.run(), "instrText").text = plain(settings["mso-field-code"])
            self.add_field_mark("separate")
            self.change(finish=lambda: self.add_field_mark("end"))
        elif "mso-tab-count" in settings:
            for _ in range(to_number(settings["mso-tab-count"].split()[0])):
                self.add_mark("tab")
            self.change(unseen=True)
        elif "mso-spacerun" in settings:
            self.change(spaces="run")

    def start_shape(self, tag: str, attributes: dict[str, str]) -> None:
        """图形照原样写成 docx 里的旧式图形, 里面的文本框另放段落"""

        paragraph = self.paragraph
        if paragraph is None or self.top.shape is None:
            shape = SubElement(self.run(), "pict")
            paragraph = self.paragraph
        else:
            shape = self.top.shape
        shape = SubElement(shape, tag.removeprefix("v:"), attributes)
        self.change(shape=shape)
        if tag == "v:imagedata":
            shape.set("id", attributes.get("src", ""))
        elif tag == "v:textbox":
            self.start_box(shape, paragraph)

    def start_box(self, shape: Element, paragraph: Element | None) -> None:
        """文本框, 结束后回到它所在的段落"""

        self.change(place=SubElement(shape, "txbxContent"), finish=lambda: self.resume(paragraph))
        self.paragraph = None

    def add_void(self, tag: str, attributes: dict[str, str], settings: Settings) -> None:
        """没有内容的标签"""

        if tag == "img":
            self.add_mark("pic")
        elif tag == "br" and settings.get("mso-break-type") != "section-break":
            self.add_mark("br")

    def handle_data(self, data: str) -> None:
        if self.top.tag == "w:data" and self.fields:
            add_form(self.fields[-1], FORM_HEAD + bytes.fromhex(data))
        if self.top.unseen:
            return

        text = data.translate(LETTERS)
        match self.top.spaces:
            case "pre":
                first, *lines = text.split("\n")
                self.add_text(first)
                for line in lines:
                    self.paragraph = None
                    self.add_text(line)
            case "run":
                self.add_text(SPACES.sub(" ", text).replace("\xa0", " "))
            case _:
                text = SPACES.sub(" ", text)
                self.add_text(text.removeprefix(" ") if self.after_space or self.paragraph is None else text)

    def add_text(self, text: str) -> None:
        """一串字, 空白已经处理好了"""

        if not text:
            return
        is_code = self.fields and "done" not in self.fields[-1].attrib
        first, *rest = text.split("\t")
        run = self.run()
        if self.top.look.is_symbol:
            for character in text.strip():
                SubElement(run, "sym", font=self.top.look.font, char=f"{ord(character):X}")
            self.after_space = False
            return
        SubElement(run, "instrText" if is_code else "t").text = first
        for part in rest:
            SubElement(run, "tab")
            SubElement(run, "t").text = part
        self.after_space = text[-1] == " "

    def add_mark(self, tag: str) -> None:
        """换行、制表符或图片"""

        SubElement(self.run(), tag)
        self.after_space = tag != "pic"

    def add_field_mark(self, kind: str) -> None:
        """域的开头, 代码和结果的分界, 或结尾"""

        mark = SubElement(self.run(), "fldChar", fldCharType=kind)
        if kind == "begin":
            self.fields.append(mark)
        elif self.fields and kind == "separate":
            self.fields[-1].set("done", "")
        elif self.fields:
            self.fields.pop()

    def refer(self, tag: str, name: str) -> None:
        """引用一条注"""

        self.references.append(SubElement(self.run(), tag, id=name))
        self.after_space = False

    def run(self) -> Element:
        """一串样子相同的字"""

        paragraph = self.paragraph
        if paragraph is None:
            paragraph = self.start_paragraph()
        run = SubElement(paragraph, "r")
        set_look(run, self.top.look)
        return run

    def start_paragraph(self) -> Element:
        """新的一段"""

        paragraph = self.paragraph = SubElement(self.container(), "p")
        self.after_space = True
        about = SubElement(paragraph, "pPr")
        if self.top.level:
            SubElement(about, "outlineLvl", val=self.top.level)
        if self.label:
            numbered = SubElement(about, "numPr")
            for name, value in zip(("numId", "ilvl"), self.label):
                SubElement(numbered, name, val=value)
            self.label = None
        set_look(about, self.top.block)
        return paragraph

    def container(self) -> Element:
        """段落往哪里放"""

        place = self.top.place
        return place.last_cell().element if isinstance(place, Table) else place

    def change(self, **settings: object) -> None:
        """改刚开始的标签的设置"""

        self.opens[-1] = replace(self.top, **settings)

    def resume(self, paragraph: Element | None) -> None:
        """从文本框回到它所在的段落"""

        self.paragraph = paragraph


def set_look(parent: Element, look: Look) -> None:
    """字的样子写成 rPr"""

    for before in parent.findall("rPr"):
        parent.remove(before)
    about = SubElement(parent, "rPr")
    if look.revision:
        SubElement(about, look.revision)
    if look.hidden:
        SubElement(about, "vanish")
    if look.struck:
        SubElement(about, "strike")
    if look.font:
        SubElement(about, "rFonts", ascii=look.font)


def to_number(text: str) -> int:
    """只认整个都是数字的, 其他的 Word 当没写"""

    return int(text) if text.isdecimal() else 0
