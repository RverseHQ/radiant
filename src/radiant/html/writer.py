import re
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any
from xml.etree.ElementTree import Element, SubElement

from radiant.html.look import PLAIN, Look
from radiant.html.tables import Table

SPACES = re.compile(r"[ \t\r\n\f]+")
"""连着的空白看上去是一个空格, 硬空格不算"""


@dataclass
class Open:
    """一个还没结束的标签, 除了名字和结束时要做的事, 都从外面继承"""

    tag: str
    place: Element | Table
    """段落放在哪里"""
    names: list[str]
    """样式表怎么称呼它"""
    look: Look = PLAIN
    block: Look = PLAIN
    """整段的样子, 编号跟着它"""
    level: str = ""
    """大纲级别"""
    numbered: str = ""
    """所在的列表"""
    spaces: str = ""
    """连着的空白怎么办: 空的是合成一个, pre 照原样, run 是 Word 写成硬空格的普通空格"""
    shape: Element | None = None
    """所在的图形"""
    in_note: bool = False
    is_frame: bool = False
    """是不是图文框"""
    unseen: bool = False
    finish: Callable[[], None] | None = None
    """结束时要做的事"""

    def inside(self, **changes: Any) -> Open:
        """里面一层标签, 没说的都和这一层一样。标准库的 replace 慢三倍"""

        changes.setdefault("finish", None)
        return Open(**self.__dict__ | changes)


class Writer:
    """把字写成 docx 那样的段落, 写在哪里、什么样子听最里面的标签的"""

    def __init__(self, opens: list[Open]) -> None:
        self.opens = opens
        self.paragraph: Element | None = None
        """正在写的段落, 没有就是还没有字"""
        self.after_space = True
        """前面是空白, 再来的空白不写"""
        self.label: tuple[str, str] | None = None
        """还没写出来的编号: 列表和第几级, 跟着下一段"""
        self.fields: list[Element] = []
        """还没结束的各层域的开头, 读完代码的有 done"""

    @property
    def place(self) -> Element:
        """段落往哪里放"""

        place = self.opens[-1].place
        return place.last_cell().element if isinstance(place, Table) else place

    def start_paragraph(self) -> Element:
        """新的一段"""

        inner = self.opens[-1]
        paragraph = self.paragraph = SubElement(self.place, "p")
        self.after_space = True
        about = SubElement(paragraph, "pPr")
        if inner.level:
            SubElement(about, "outlineLvl", val=inner.level)
        if self.label:
            numbered = SubElement(about, "numPr")
            for name, value in zip(("numId", "ilvl"), self.label):
                SubElement(numbered, name, val=value)
            self.label = None
        inner.block.write(about)
        return paragraph

    def open_paragraph(self) -> Element:
        """正在写的段落, 没有就另起一段"""

        return self.start_paragraph() if self.paragraph is None else self.paragraph

    def end_paragraph(self) -> None:
        """后面的字另起一段"""

        self.paragraph = None

    def write_label(self) -> None:
        """后面没有字的编号单独成一段"""

        if self.label:
            self.start_paragraph()

    def run(self) -> Element:
        """一串样子相同的字"""

        run = SubElement(self.open_paragraph(), "r")
        self.opens[-1].look.write(run)
        return run

    def add(self, tag: str, **attributes: str) -> Element:
        """换行、图片、注的标记等不是字的东西"""

        self.after_space = tag in ("br", "tab")
        return SubElement(self.run(), tag, attributes)

    def add_data(self, data: str) -> None:
        """网页里的一串字。可以在这里断行的记号平时看不见, 不断行的连字符就是连字符"""

        text = data.replace("\xad", "").replace("\u2011", "-").replace("\r", "")
        match self.opens[-1].spaces:
            case "pre":
                first, *lines = text.split("\n")
                self.add_text(first)
                for line in lines:
                    self.end_paragraph()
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

        run = self.run()
        look = self.opens[-1].look
        self.after_space = text[-1] == " " and not look.is_symbol
        if look.is_symbol:
            for character in text.strip():
                SubElement(run, "sym", font=look.font, char=f"{ord(character):X}")
            return

        is_code = any("done" not in begin.attrib for begin in self.fields)
        first, *rest = text.split("\t")
        SubElement(run, "instrText" if is_code else "t").text = first
        for part in rest:
            SubElement(run, "tab")
            SubElement(run, "t").text = part

    def add_field_mark(self, kind: str) -> None:
        """域的开头, 代码和结果的分界, 或结尾"""

        mark = SubElement(self.run(), "fldChar", fldCharType=kind)
        if kind == "begin":
            self.fields.append(mark)
        elif self.fields and kind == "separate":
            self.fields[-1].set("done", "")
        elif self.fields:
            self.fields.pop()
