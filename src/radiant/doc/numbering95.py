from bisect import bisect_right
from typing import NamedTuple
from xml.etree.ElementTree import Element, SubElement

from radiant.doc.binary import number
from radiant.doc.numbering import FORMATS
from radiant.doc.settings import Settings
from radiant.doc.word95 import WESTERN, Text95

NUMBER, BULLET, SKIPPED = 10, 11, 12
"""段落的编号有几种: 接着数, 项目符号, 自己不编但也不打断。1 到 9 是大纲的各级"""

OUTLINE = range(1, 10)
"""大纲的各级"""

LEVEL = 16
"""一级的写法占几个字节, 用到的字另外放在后面, 中间隔着 4 个字节"""


class Level(NamedTuple):
    """一级编号的写法"""

    format: str
    text: str
    """编号的样子, 其中的 %1 是第一级的数"""
    start: int = 1


DEFAULT_OUTLINE = [
    Level("upperRoman", "%1."),
    Level("upperLetter", "%2."),
    Level("decimal", "%3."),
    Level("lowerLetter", "%4)"),
    Level("decimal", "(%5)"),
    Level("lowerLetter", "(%6)"),
    Level("lowerRoman", "(%7)"),
    Level("lowerLetter", "(%8)"),
    Level("lowerRoman", "(%9)"),
]
"""一节没有规定大纲的写法时用的"""

type Running = dict[str, tuple[object, int]]
"""一个地方正在数的编号和大纲, 各是什么写法, 哪个列表"""


class Lists:
    """Word 95 没有列表, 编号的写法存在每个段落或它的样式上。这里照 Word 数的办法补上列表, 让段落引用"""

    def __init__(self, text: Text95) -> None:
        self.text = text
        self.root = Element("numbering")
        self.bullets = self.add([Level("bullet", "")])
        self.styled: Running = {}
        """样式带的编号, 全文连着数"""
        self.ends, details = text.places("sections")
        self.sections = [text.read_section(end, about) for end, about in zip(self.ends[1:], details)]

    def number(self, paragraphs: list[tuple[int, Settings]]) -> list[tuple[int, Settings]]:
        """给有编号的段落加上所属的列表"""

        numbered = []
        columns: dict[int, Running] = {}
        """直接写在段落上的编号, 表格的每一列各数各的, 进出表格重新数"""
        column, was_in_table = 0, False
        for mark, settings in paragraphs:
            in_table, character = bool(settings.get("in_table")), self.text.characters[mark]
            if in_table != was_in_table:
                columns.clear()
                column, was_in_table = 0, in_table
            if settings.get("ends_row"):
                column = 0
            elif character in "\r\x07\f":
                settings = settings | self.place(mark, settings, columns.setdefault(column, {}))
                column += character == "\x07"
            numbered.append((mark, settings))
        return numbered

    def place(self, mark: int, settings: Settings, running: Running) -> Settings:
        """一个段落属于哪个列表的哪一级"""

        style = settings["pStyle"]
        own = self.text.style_settings.get(style, {}) | settings
        is_styled = "old_level" not in settings
        kind = own.get("old_level", 0)
        if kind == BULLET:
            return {"numId": self.bullets, "ilvl": 0}
        if kind == NUMBER:
            level = read_level(own.get("old_number", b""))
            if is_styled:
                return {"numId": self.join(self.styled, str(style), None, [level]), "ilvl": 0}
            return {"numId": self.join(running, "number", level[:2], [level]), "ilvl": 0}
        if kind in OUTLINE:
            running.pop("number", None)
            if is_styled:
                name = self.join(self.styled, "outline", None, self.style_outline())
            else:
                outline = self.sections[bisect_right(self.ends, mark) - 1].get("old_outline", b"")
                name = self.join(running, "outline", outline, read_outline(outline) if outline else DEFAULT_OUTLINE)
            return {"numId": name, "ilvl": kind - 1}
        if kind != SKIPPED:
            running.clear()
        return {}

    def join(self, running: Running, slot: str, form: object, levels: list[Level]) -> int:
        """接着数, 换了写法就另起一个列表"""

        if slot not in running or running[slot][0] != form:
            running[slot] = form, self.add(levels)
        return running[slot][1]

    def add(self, levels: list[Level]) -> int:
        """一个新的列表, 返回它的编号"""

        name = len(self.root) // 2 + 1
        series = SubElement(self.root, "abstractNum", abstractNumId=str(name))
        SubElement(SubElement(self.root, "num", numId=str(name)), "abstractNumId", val=str(name))
        for depth, level in enumerate(levels):
            element = SubElement(series, "lvl", ilvl=str(depth))
            for tag, value in (("start", level.start), ("numFmt", level.format), ("lvlText", level.text)):
                SubElement(element, tag, val=str(value))
        return name

    def style_outline(self) -> list[Level]:
        """标题等样式带的大纲, 各级的写法在各自的样式里"""

        forms = {
            style.get("old_level", 0): style.get("old_number", b"") for style in reversed(self.text.style_settings.values())
        }
        levels: list[Level] = []
        for depth in range(len(OUTLINE)):
            levels.append(read_level(forms.get(depth + 1, b""), depth=depth, above=levels[-1].text if levels else ""))
        return levels


def read_outline(data: bytes) -> list[Level]:
    """一节规定的大纲各级的写法, 用到的字全部挨着放在后面"""

    text = data[len(OUTLINE) * LEVEL + 4 :]
    levels: list[Level] = []
    for depth in range(len(OUTLINE)):
        head = data[depth * LEVEL : (depth + 1) * LEVEL]
        levels.append(read_level(head + bytes(4) + text, depth, levels[-1].text if levels else ""))
        text = text[head[1] + head[2] :]
    return levels


def read_level(data: bytes, depth: int = 0, above: str = "") -> Level:
    """一级的写法: 格式, 数前面几个字, 后面几个字, 带不带上一级的编号"""

    head, text = data[:LEVEL].ljust(LEVEL, b"\0"), data[LEVEL + 4 :].decode(WESTERN, "replace")
    before, after = head[1], head[1] + head[2]
    shown = f"{text[:before]}%{depth + 1}{text[before:after]}"
    return Level(FORMATS.get(head[0], "decimal"), above + shown if head[3] & 4 else shown, number(head[10:12]))
