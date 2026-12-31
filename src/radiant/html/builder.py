from collections.abc import Container
from dataclasses import replace
from xml.etree.ElementTree import Element, SubElement

from radiant.docx.formulas import marks
from radiant.forms import read_form
from radiant.html.css import Settings, Sheet, names, plain, read_settings
from radiant.html.lists import Lists
from radiant.html.look import STRUCK, Look
from radiant.html.tables import Table
from radiant.html.tags import Tag, split
from radiant.html.writer import Open, Writer

VOID = {"area", "base", "br", "col", "embed", "frame", "hr", "img", "input", "link", "meta", "param", "source", "wbr"}
"""没有内容也没有结尾的标签"""

HEADINGS = {f"h{n}": str(n - 1) for n in range(1, 7)}
"""标题标签和它的大纲级别"""

CELLS = {"td", "th", "caption"}
ROWS = {"tr", *CELLS}
"""表格里的标签, 没写结尾时到下一个同类的开始为止"""

BLOCKS = {
    *HEADINGS,
    *ROWS,
    *("p", "div", "ul", "ol", "li", "dl", "dt", "dd", "dir", "menu", "table", "hr"),
    *("blockquote", "center", "address", "pre", "form", "body"),
}
"""自成一段的标签。HTML 5 新加的 Word 不认识, 都当行内的"""

BOX = "v:textbox"
"""图形里的文本框"""

WALLS = {"table", BOX, *CELLS}
"""里面自成一体, 里外的标签互不影响"""

THROUGH = {"table", "body", "html"}
"""这几个标签的结尾不管里面还有什么没结束"""

UNSEEN = {"title", "style", "script", "object", "applet", "rp", "xml"}
"""里面的字看不见的标签"""

NOTES = {"footnote": "footnotes", "endnote": "endnotes", "comment": "comments"}
"""几种注归到哪个部件"""

FIELD_MARKS = {"field-begin": "begin", "field-separator": "separate", "field-end": "end"}
"""Word 用没有内容的 span 标出域"""

BRACKETED = {"m:d", "m:nary"}
"""公式里带括号的和带求和号的部分"""

MARKS = {"m:chr": "chr", "m:begchr": "begChr", "m:sepchr": "sepChr", "m:endchr": "endChr"}
"""写着括号或求和号的标签, 和 docx 里的名字"""

COLUMNS = 63
"""Word 的表格最多这么多列"""


class Style:
    """一个标签的样式, 写得一模一样的标签共用"""

    def __init__(self, tag: str, attributes: dict[str, str], sheet: Sheet) -> None:
        self.names = names(tag, attributes)
        self.own = read_settings(attributes.get("style", ""))
        self.settings = sheet.settings(self.names, []) | self.own
        self.depends = any(outer for outer, _ in sheet.matching(self.names))
        """样式表里有要看外层的规则, 每次都得重算"""
        self.looks: dict[Look, Look] = {}
        """外面的样子 -> 里面的样子"""


class Builder:
    """把网页写成 docx 那样的段落和表格"""

    def __init__(self, sheet: Sheet, lists: Lists, has_body: bool) -> None:
        self.sheet = sheet
        self.lists = lists
        self.has_body = has_body
        """有没有写 body 标签, 没写也能看"""
        self.styles: dict[Tag, Style] = {}
        self.is_over = False
        """整个网页已经结束, 后面再接一个网页也看不见"""

        self.body = Element("body")
        self.opens = [Open("", self.body, [])]
        self.writer = Writer(self.opens)
        self.notes = {kind: Element(kind) for kind in NOTES.values()}
        self.references: list[Element] = []
        """正文里注的标记"""
        self.margins: dict[str, Element] = {}
        """页眉页脚, 按编号找"""
        self.pages: list[tuple[int, Settings]] = []
        """每一节从正文的第几个元素开始, 和它的页面设置"""

    @property
    def top(self) -> Open:
        """最里面的标签"""

        return self.opens[-1]

    def read(self, source: str) -> None:
        """从头读到尾"""

        for item in split(source):
            if isinstance(item, str):
                self.add_data(item)
            elif item.is_end:
                self.end_tag(item.name)
            else:
                self.start_tag(item)
                if item.is_closed and ":" in item.name:  # 只有带前缀的真能这样结束, <p/> 就是 <p>
                    self.end_tag(item.name)
        self.leave(1)  # 没写结尾的都到此为止

    def start_tag(self, item: Tag) -> None:
        """标签的开头"""

        tag, attributes = item.name, item.attributes
        if self.top.unseen and (tag != "body" or self.is_over):
            if tag not in VOID:
                self.opens.append(replace(self.top, tag=tag, finish=None))
            return

        if "v:shape" in attributes:  # 文本框里的字也可以写在图形外面, 用 div 指明是哪个图形
            tag = BOX
        self.end_unfinished(tag)
        if tag in ROWS and not isinstance(self.top.place, Table):  # 不在表格里, 当它不存在
            return
        if tag in BLOCKS:
            self.writer.end_paragraph()

        if item not in self.styles:
            self.styles[item] = Style(tag, attributes, self.sheet)
        style = self.styles[item]
        settings = style.settings
        if style.depends:
            settings = self.sheet.settings(style.names, [outer.names for outer in self.opens]) | style.own
        if tag in VOID:
            self.add_void(tag, settings)
            return

        outside = self.top.look
        if style.depends or outside not in style.looks:
            style.looks[outside] = outside.inside(tag, attributes, settings)
        self.opens.append(replace(self.top, tag=tag, names=style.names, look=style.looks[outside], finish=None))
        if tag in BLOCKS:
            self.start_block(tag, attributes, settings)
        elif tag.startswith("v:"):
            self.start_shape(tag, attributes)
        elif tag.startswith("m:"):
            self.start_formula(tag, attributes)
        else:
            self.start_inline(tag, settings)

    def end_tag(self, tag: str) -> None:
        """标签的结尾"""

        tags = {tag, BOX} if tag == "div" else {tag}
        found = self.end(tags, {"table"} if tag in ROWS else set() if tag in THROUGH else WALLS - tags)
        if tag in BLOCKS and (found or tag not in ROWS) and not self.top.unseen:
            self.writer.end_paragraph()
        if tag in ("body", "html") or tag == "head" and self.has_body:  # 从这里到下一个 body, 写了什么都看不见
            self.top.unseen = self.top.tag != "body"
        if tag == "html" and all(outer.tag != "html" for outer in self.opens):
            self.is_over = True

    def add_data(self, data: str) -> None:
        """标签之间的字"""

        if self.top.tag == "w:data" and self.writer.fields:
            read_form(self.writer.fields[-1], bytes.fromhex(data))
        if not self.top.unseen:
            self.writer.add_data(data)

    def end_unfinished(self, tag: str) -> None:
        """有些标签可以不写结尾, 到这个标签为止"""

        if tag in BLOCKS:
            self.end({"p"}, WALLS)
        if tag == "li":
            self.end({"li"}, {"ul", "ol", *WALLS})
        elif tag in ROWS:
            while self.end(CELLS if tag in CELLS else ROWS, {"table"}):
                pass

    def end(self, tags: Container[str], walls: Container[str]) -> bool:
        """结束最近的一个标签和它里面的, 不越过 walls"""

        for n in range(len(self.opens) - 1, 0, -1):
            tag = self.opens[n].tag
            if tag in tags:
                struck = [inner.tag for inner in self.opens[n + 1 :] if inner.tag in STRUCK]
                self.leave(n)
                if tag == "p" and struck and not self.top.look.struck:  # 跨段的删除线到了下一段还在
                    self.opens.append(replace(self.top, tag=struck[0], look=replace(self.top.look, struck=True), finish=None))
                return True
            if tag in walls:
                break
        return False

    def leave(self, depth: int) -> None:
        """离开更深的标签"""

        while len(self.opens) > depth:
            finish = self.opens.pop().finish
            if finish:
                finish()

    def start_block(self, tag: str, attributes: dict[str, str], settings: Settings) -> None:
        """自成一段的标签"""

        top, place = self.top, self.top.place
        is_framed = top.is_frame
        top.block, top.shape, top.is_frame, top.unseen = top.look, None, False, False
        outline = settings.get("mso-outline-level", "")
        if tag in HEADINGS:
            top.level = HEADINGS[tag]
        elif outline:
            top.level = str(int(outline) - 1) if outline.isdecimal() else ""
        elif attributes.get("class") == "MsoTitle":  # “标题”样式, 没有大纲级别
            top.level = "0"
        if tag == "pre" or settings.get("white-space") == "pre":
            top.spaces = "pre"

        if tag == "table" and not is_framed:  # 图文框外面套的表格只给浏览器定位用
            self.writer.write_label()
            table = top.place = Table(self.writer.place)
            top.finish = table.finish
        elif tag in ROWS and isinstance(place, Table):
            self.start_row_or_cell(tag, attributes, place)
        elif tag in ("ol", "ul"):
            format = attributes.get("type") or settings.get("list-style-type", "")
            top.numbered = self.lists.add_html(tag, format, attributes.get("start", ""))

        if "mso-list" in settings:
            self.start_item(self.lists.find_word(settings["mso-list"]))
        elif tag == "li":
            self.start_item((self.item_list(attributes.get("value", "")), "0"))
        self.start_part(attributes.get("id", ""), settings)

    def start_row_or_cell(self, tag: str, attributes: dict[str, str], table: Table) -> None:
        """表格的一行、一格, 或占满一行的表题"""

        if tag == "tr":
            table.start_row()
            return
        if tag == "caption":
            table.rows.append([])
        columns = 0 if tag == "caption" else min(to_number(attributes.get("colspan", "")), COLUMNS) or 1
        self.top.place = table.start_cell(columns, to_number(attributes.get("rowspan", "")) or 1)

    def item_list(self, value: str) -> str:
        """li 所在的列表, value 是它改从几开始数。没有写在列表里的画成圆点"""

        before = self.top.numbered
        numbered = before or self.lists.add_html("ul", "", "")
        if value.isdecimal():
            numbered = self.lists.restart(numbered, value)
            for outer in self.opens:
                if outer.numbered == before:
                    outer.numbered = numbered
        return numbered

    def start_item(self, label: tuple[str, str] | None) -> None:
        """有编号的一项, 编号写在里面的第一段前面"""

        self.writer.write_label()
        self.writer.label = label
        self.top.finish = self.writer.write_label

    def start_part(self, name: str, settings: Settings) -> None:
        """Word 用 div 标出的注、页眉页脚、图文框和节"""

        kind = settings.get("mso-element", "")
        if kind in ("header", "footer"):  # 写在正文里的, 正文里也照样看得见
            self.top.place = self.margins[name] = SubElement(self.writer.place, "margin")
        elif kind in NOTES:
            notes = self.notes[NOTES[kind]]
            self.top.place = SubElement(notes, "note", id=name or str(len(notes)), author="")
            self.top.in_note = True
        elif kind.startswith(("frame", "dropcap")):
            self.top.is_frame = True
        elif "page" in settings and self.top.place is self.body:
            self.pages.append((len(self.body), self.sheet.special.get(f"@page {settings['page']}", {})))

    def start_inline(self, tag: str, settings: Settings) -> None:
        """行内的标签, 字以外的东西 Word 写成带 mso- 的 span"""

        top, writer = self.top, self.writer
        special = settings.get("mso-special-character", "")
        if tag in UNSEEN or special or settings.get("mso-list", "").lower() == "ignore":
            top.unseen = True

        if tag == "o:p" and writer.paragraph is not None:  # 总在段尾, 它的样子就是段落标记的, 编号跟着它
            top.look.write(writer.paragraph[0])
        if "mso-comment-author" in settings and len(self.notes["comments"]):
            self.notes["comments"][-1].set("author", plain(settings["mso-comment-author"]))
        if not top.in_note:
            if special == "comment":
                self.refer("comment", str(sum(mark.tag == "commentReference" for mark in self.references)))
            for kind in ("footnote", "endnote"):
                if f"mso-{kind}-id" in settings:
                    self.refer(kind, settings[f"mso-{kind}-id"])

        if settings.get("mso-element") in FIELD_MARKS:
            writer.add_field_mark(FIELD_MARKS[settings["mso-element"]])
        elif "mso-field-code" in settings:
            writer.add_field_mark("begin")
            writer.add_text(plain(settings["mso-field-code"]))
            writer.add_field_mark("separate")
            top.finish = lambda: writer.add_field_mark("end")
        elif "mso-tab-count" in settings:
            count = settings["mso-tab-count"].partition(" ")[0]  # 后面可能还有前导符的样子
            for _ in range(to_number(count)):
                writer.add("tab")
            top.unseen = True
        elif "mso-spacerun" in settings:
            top.spaces = "run"

    def refer(self, kind: str, name: str) -> None:
        """引用一条注"""

        self.references.append(self.writer.add(f"{kind}Reference", id=name))

    def start_shape(self, tag: str, attributes: dict[str, str]) -> None:
        """图形照原样写成 docx 里的旧式图形, 里面的文本框另放段落"""

        top, writer = self.top, self.writer
        parent = SubElement(writer.run(), "pict") if top.shape is None else top.shape
        top.shape = SubElement(parent, tag.removeprefix("v:"), attributes)
        if tag == "v:imagedata":
            top.shape.set("id", attributes.get("src", ""))
        elif tag == BOX:
            around = writer.paragraph
            top.place = SubElement(top.shape, "txbxContent")
            top.finish = lambda: setattr(writer, "paragraph", around)  # 回到它所在的段落
            writer.end_paragraph()

    def start_formula(self, tag: str, attributes: dict[str, str]) -> None:
        """公式的标签, 括号和求和号写在设置里, 读到各部分时才放进去"""

        top, outer = self.top, self.opens[-2]
        if tag in BRACKETED:
            settings = top.formula = {}
            top.finish = lambda: self.writer.add_text(marks(tag[2:], settings)[2])
        elif top.formula is None:
            return
        elif tag in MARKS:
            top.formula[MARKS[tag]] = attributes.get("m:val", "")
        elif outer.tag in BRACKETED and tag != f"{outer.tag}pr":
            before, between, _ = marks(outer.tag[2:], top.formula)
            self.writer.add_text(between if "" in top.formula else before)
            top.formula[""] = "写过开头了"

    def add_void(self, tag: str, settings: Settings) -> None:
        """没有内容的标签, 看得见的只有图片和换行"""

        if tag == "img":
            self.writer.add("pic")
        elif tag == "br" and settings.get("mso-break-type") != "section-break":
            self.writer.add("br")


def to_number(text: str) -> int:
    """只认整个都是数字的, 其他的 Word 当没写"""

    return int(text) if text.isdecimal() else 0
