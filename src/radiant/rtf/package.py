import re
from xml.etree.ElementTree import Element, SubElement

from radiant.rtf.fonts import CHINESE, WESTERN, Font, read_fonts
from radiant.rtf.groups import Group, numbers, parse, plain
from radiant.rtf.numbering import Numbering
from radiant.rtf.story import Story

MARGINS = {
    "header": ("headerReference", "default"),
    "headerr": ("headerReference", "default"),
    "headerl": ("headerReference", "even"),
    "headerf": ("headerReference", "first"),
    "footer": ("footerReference", "default"),
    "footerr": ("footerReference", "default"),
    "footerl": ("footerReference", "even"),
    "footerf": ("footerReference", "first"),
}
"""各种页眉页脚的组"""

HEADING = re.compile(r"(?:heading|标题) ([1-9])\s*(?:,|$)|(?:title|标题)\s*(?:,|$)", re.IGNORECASE)
"""标题样式的名字, 逗号后面是别名"""


class Package:
    """把 RTF 翻译成 docx 的各个部件, 只写读法会看的元素"""

    def __init__(self, data: bytes) -> None:
        self.codec = ""
        """文件头说明的编码"""
        self.western = WESTERN
        """西文字体的编码"""
        self.fonts: dict[int, Font] = {}
        self.font = 0
        """没有说明字体的字用的"""
        self.headings = {n: n - 1 for n in range(1, 10)}
        """标题样式是第几级, 从 0 开始。没有样式表时 Word 用自带的, 前九个就是标题"""
        self.numbering = Numbering()
        self.parts = {kind: Element(kind) for kind in ("footnotes", "endnotes", "comments", "styles", "settings")}
        self.parts["numbering"] = self.numbering.root
        self.linked: dict[str, tuple[str, str]] = {}
        self.margins: dict[str, Element] = {}
        """各个页眉页脚"""
        self.section = Element("sectPr")
        """现在这一节的设置"""
        self.has_footnotes = False
        """文件头说明了脚注放在哪里"""

        self.root = Element("document")
        body = SubElement(self.root, "body")
        Story(self, body).read_all(parse(data))
        body.append(self.section)

    def part(self, kind: str) -> Element:
        """某一种部件, 没用到就是空的"""

        return self.parts[kind]

    def parse(self, path: str) -> Element:
        """一个页眉或页脚"""

        return self.margins[path]

    def plain(self, group: Group) -> str:
        """组里的字, 不管样子"""

        return plain(group, self.document_codec)

    @property
    def document_codec(self) -> str:
        """和字体无关的字的编码。连字体表都没有时 Word 按系统的编码读, 这里当成中文系统"""

        return self.codec or (WESTERN if self.fonts else CHINESE)

    def add_fonts(self, group: Group) -> None:
        """字体表。文件头没说明编码, 又有中文字体, 就是中文文件"""

        self.fonts = read_fonts(group, self.western)
        if not self.codec and any(font.codec == CHINESE for font in self.fonts.values()):
            self.codec = self.western = CHINESE
            self.fonts = read_fonts(group, CHINESE)

    def add_styles(self, group: Group) -> None:
        """样式表。段落和文字的设置都直接写在正文里, 所以只要知道哪些样式是标题"""

        self.headings = {}
        for style in group:
            if isinstance(style, Group) and (heading := HEADING.match(self.plain(style).strip(" ;"))):
                self.headings[numbers(style).get("s", -1)] = int(heading[1] or 1) - 1

    def end_section(self) -> Element:
        """现在这一节的设置, 换下一节"""

        ended, self.section = self.section, Element("sectPr")
        return ended

    def add_margin(self, group: Group) -> None:
        """一个页眉或页脚"""

        tag, kind = MARGINS[group.name]
        path = str(len(self.margins))
        self.linked[path] = tag, path
        self.margins[path] = Story(self, Element("margin")).read_all(group)
        SubElement(self.section, tag, type=kind, id=path)

    def add_note(self, kind: str, group: Group, author: str = "") -> Element:
        """一条注, 返回正文里的标记"""

        notes = self.parts[f"{kind}s"]
        name = str(len(notes))
        note = SubElement(notes, "note", id=name, author=author)
        Story(self, note).read_all(group)
        return Element(f"{kind}Reference", id=name)
