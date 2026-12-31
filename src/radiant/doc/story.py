import re
import struct
from bisect import bisect_left, bisect_right
from copy import copy
from itertools import pairwise
from xml.etree.ElementTree import Element, SubElement

from radiant.doc.binary import number
from radiant.doc.drawings import is_picture
from radiant.doc.settings import Settings
from radiant.doc.styles import paragraph_settings, run_settings
from radiant.doc.text import Text
from radiant.docx.styles import Styles
from radiant.forms import read_form
from radiant.tables import Row, Tables

CONTROLS = re.compile(r"([\x00-\x1f])")
CONTROLS_AND_SYMBOLS = re.compile(r"([\x00-\x1f(])")
"""要单独处理的字, 后一种用在插入过符号的地方"""

SPECIAL = {"\t": "tab", "\v": "br", "\f": "br", "\r": "br", "\x0e": "br", "\x1e": "noBreakHyphen"}
"""有自己的元素的字"""

DATA_MARK, SYMBOL_MARK = "\x01", "("
"""图片或域附带的数据, 符号字体里的一个图形, 真正的内容写在设置里"""

COMMENT_MARK = "\x05"
"""批注的标记"""

PLAIN: Settings = {}
"""什么都没设的样子"""

FIELD_MARKS = {"\x13": "begin", "\x14": "separate", "\x15": "end"}


class Stories:
    """把一段位置里的字写成 docx 那样的段落和表格"""

    def __init__(self, text: Text, fonts: list[str], styles: Styles) -> None:
        self.text = text
        self.fonts = fonts
        self.styles = styles
        self.paragraphs = [(end - 1, settings) for _, end, settings in text.stretches("paragraphs")]
        """每个段落标记的位置和段落的设置"""
        self.starts: list[int] = []
        self.looks: list[Settings] = []
        """每一段样子相同的字从哪里开始, 是什么样子"""
        for start, _, settings in text.stretches("characters"):
            if not self.looks or settings is not self.looks[-1]:
                self.starts.append(start)
                self.looks.append(settings)
        self.anchors: dict[int, list[Element]] = {}
        """某个位置上的注和图形, 放在那里的字前面"""
        self.sections: dict[int, Element] = {}
        """每一节到哪里为止, 和这一节的设置"""
        self.known: dict[tuple[int, int | str], Element] = {}
        """写好的设置, 一份文档里只有几种, 大家共用"""
        self.fields: list[Element] = []
        """还没结束的各层域最近的一个标记, 是开头就还在读代码"""

    def anchor(self, at: int, element: Element) -> None:
        """在某个位置放一个注或图形, 那里的字从这里断开"""

        n = bisect_right(self.starts, at)
        if self.starts[n - 1] != at:
            self.starts.insert(n, at)
            self.looks.insert(n, self.looks[n - 1])
        self.anchors.setdefault(at, []).append(element)

    def fill(self, parent: Element, start: int, end: int) -> Element:
        """把这一段位置里的段落和表格放进去"""

        self.fields = []
        tables = Tables(parent)
        last_settings: Settings = {}
        first, last = (bisect_left(self.paragraphs, at, key=lambda paragraph: paragraph[0]) for at in (start, end))
        for mark, settings in self.paragraphs[first:last]:
            character = self.text.characters[mark]
            if character in "\r\x07" or mark + 1 in self.sections:  # 分节符和分页符是同一个字, 分页不结束段落
                depth = settings.get("depth", settings.get("in_table", 0)) & 0xFF  # 坏文件里可能写着几百万层
                if depth and (settings.get("ends_row") or settings.get("ends_inner_row")):
                    if mark in self.anchors:
                        tables.hang(depth, self.paragraph(start, mark, settings))
                    tables.end_row(depth, read_row(settings, last_settings))
                else:
                    ends_cell = character == "\x07" or bool(settings.get("ends_inner_cell"))
                    tables.add(self.paragraph(start, mark, settings), depth, ends_cell)
                    last_settings = settings
                start = mark + 1
        tables.leave(0)
        return parent

    def paragraph(self, start: int, mark: int, settings: Settings) -> Element:
        """一个段落, 到段落标记为止"""

        element = Element("p")
        style = str(settings.get("pStyle", 0))
        look = self.looks[bisect_right(self.starts, mark) - 1]
        about = self.paragraph_settings(settings, look, style)
        if mark + 1 in self.sections:
            about = copy(about)
            about.append(self.sections[mark + 1])
        element.append(about)

        first, last = bisect_right(self.starts, start), bisect_left(self.starts, mark)
        edges = sorted({start, *self.starts[first:last], mark})
        before = PLAIN
        for look, (left, right) in zip(self.looks[first - 1 : last], pairwise(edges)):
            if self.text.characters[left] == COMMENT_MARK:  # 标记自己常常是隐藏的, 批注显不显示看它前面的字
                look = before
            before = look
            run = SubElement(SubElement(element, "del") if look.get("deleted") else element, "r")
            run.append(self.run_settings(look, style))
            run.extend(self.anchors.get(left, ()))
            special = CONTROLS_AND_SYMBOLS if "symbol" in look else CONTROLS
            for text in special.split(self.text.characters[left:right]):
                if text:
                    self.add_text(run, text, look)
        if mark in self.anchors:
            SubElement(element, "r").extend(self.anchors[mark])
        return element

    def paragraph_settings(self, settings: Settings, look: Settings, style: str) -> Element:
        """段落的设置, look 是段落标记的样子"""

        if (id(settings), id(look)) not in self.known:
            element = self.known[id(settings), id(look)] = paragraph_settings(settings)
            own = run_settings(look, self.fonts, self.styles, style)
            for name, tag in (("added", "ins"), ("deleted", "del")):
                if look.get(name):
                    SubElement(own, tag)
            element.append(own)
        return self.known[id(settings), id(look)]

    def run_settings(self, look: Settings, style: str) -> Element:
        """一段字的设置"""

        if (id(look), style) not in self.known:
            self.known[id(look), style] = run_settings(look, self.fonts, self.styles, style)
        return self.known[id(look), style]

    def add_text(self, run: Element, text: str, look: Settings) -> None:
        """一串普通的字, 或一个特殊的字"""

        if text == SYMBOL_MARK and "symbol" in look:
            code, font = divmod(look["symbol"], 1 << 16)
            SubElement(run, "sym", font=self.fonts[font], char=f"{code:X}")
        elif text >= " ":
            is_code = self.fields and self.fields[-1].get("fldCharType") == "begin"
            SubElement(run, "instrText" if is_code else "t").text = text
        elif text in FIELD_MARKS and look.get("is_special"):
            self.add_field_mark(run, FIELD_MARKS[text])
        elif text in SPECIAL:
            SubElement(run, SPECIAL[text])
        elif text == DATA_MARK and "data" in look:
            at = look["data"]
            data = self.text.data[at : at + number(self.text.data[at : at + 4])]  # 开头是整块的长度
            if look.get("is_field_data"):
                if self.fields:
                    read_form(self.fields[-1], data[number(data[4:6]) :])
            elif look.get("is_object") or data and is_picture(data):  # 对象的图和它自己存在一起
                SubElement(run, "pic")

    def add_field_mark(self, run: Element, kind: str) -> None:
        """域的开头, 代码和结果的分界, 或结尾"""

        mark = SubElement(run, "fldChar", fldCharType=kind)
        if kind != "begin" and self.fields:
            self.fields.pop()
        if kind != "end":
            self.fields.append(mark)


def read_row(settings: Settings, last: Settings) -> Row:
    """行尾写着的这一行的设置, last 是这一行最后一段的"""

    layout = settings.get("cells", bytes(3))
    count = layout[0]
    merges = [
        # 每格 20 个字节, 开头是合并。横着的 1 是首格, 2 是并进了左边的, 规范写反了
        (
            ("", "restart", "continue", "continue")[merge & 3],
            ("restart" if merge & 0x40 else "continue") if merge & 0x20 else "",
        )
        for merge in layout[3 + count * 2 :: 20]
    ]

    # 老文件把浮动的表格放在图文框里, 位置写在每个段落上
    style, x, y, fits_content = (settings.get(name, 0) for name in ("table_style", "x", "y", "fits_content"))
    place = (x, y) if x or y else (last.get("frame_x", 0), last.get("frame_y", 0))
    return Row(struct.unpack_from(f"<{count + 1}h", layout, 1), merges, (style, fits_content, *place))
