import re
from xml.etree.ElementTree import Element, SubElement

from radiant.rtf.fonts import Fonts
from radiant.rtf.groups import Group, numbers, parse
from radiant.rtf.numbering import Numbering
from radiant.rtf.story import Story
from radiant.translation import Translation

HEADING = re.compile(r"(?:heading|标题) ([1-9])\s*(?:,|$)|(?:title|标题)\s*(?:,|$)", re.IGNORECASE)
"""标题样式的名字, 逗号后面是别名"""


class Package(Translation):
    """把 RTF 翻译成 docx 的各个部件"""

    def __init__(self, data: bytes) -> None:
        super().__init__()
        self.fonts = Fonts()
        self.headings = {n: n - 1 for n in range(1, 10)}
        """标题样式是第几级, 从 0 开始。没有样式表时 Word 用自带的, 前九个就是标题"""
        self.numbering = Numbering()
        self.parts["numbering"] = self.numbering.root
        self.section = Element("sectPr")
        """现在这一节的设置"""
        self.has_footnotes = False
        """文件头说明了脚注放在哪里"""

        body = SubElement(self.root, "body")
        Story(self, body).read_all(parse(data))
        body.append(self.section)

    def add_styles(self, group: Group) -> None:
        """样式表。段落和文字的设置都直接写在正文里, 所以只要知道哪些样式是标题"""

        self.headings = {}
        for style in group:
            if isinstance(style, Group) and (heading := HEADING.match(self.fonts.plain(style).strip(" ;"))):
                self.headings[numbers(style).get("s", -1)] = int(heading[1] or 1) - 1

    def end_section(self) -> Element:
        """现在这一节的设置, 换下一节"""

        ended, self.section = self.section, Element("sectPr")
        return ended

    def add_note(self, kind: str, group: Group, author: str = "") -> Element:
        """一条注, 返回正文里的标记"""

        notes = self.parts[f"{kind}s"]
        name = str(len(notes))
        note = SubElement(notes, "note", id=name, author=author)
        Story(self, note).read_all(group)
        return Element(f"{kind}Reference", id=name)
