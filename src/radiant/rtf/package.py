from xml.etree.ElementTree import Element, SubElement

from radiant.errors import DamagedError
from radiant.rtf.fonts import Font, plain, read_fonts
from radiant.rtf.groups import Group, parse
from radiant.rtf.numbering import add_lists, add_series
from radiant.rtf.story import Story
from radiant.rtf.styles import read_styles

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

NOTES = {"footnote": "footnotes", "endnote": "endnotes", "comment": "comments"}
"""三种注和它们的部件"""


class Package:
    """把 RTF 翻译成 docx 的各个部件, 只写读法会看的元素"""

    def __init__(self, data: bytes) -> None:
        self.codec = "cp1252"
        """没有说明字符集的字用的"""
        self.fonts: dict[int, Font] = {}
        self.font = 0
        """没有说明字体的字用的"""
        self.parts = {kind: Element(kind) for kind in (*NOTES.values(), "styles", "numbering", "settings")}
        self.linked: dict[str, tuple[str, str]] = {}
        self.margins: dict[str, Element] = {}
        """各个页眉页脚"""
        self.section = Element("sectPr")
        """现在这一节的设置"""

        outside = parse(data)
        document = next((item for item in outside if isinstance(item, Group)), None)
        if document is None:
            raise DamagedError("RTF 里没有内容")
        self.root = Element("document")
        body = SubElement(self.root, "body")
        Story(self, body).read_all(document)
        body.append(self.section)

    def part(self, kind: str) -> Element:
        """某一种部件, 没用到就是空的"""

        return self.parts[kind]

    def parse(self, path: str) -> Element:
        """一个页眉或页脚"""

        return self.margins[path]

    def read_table(self, group: Group) -> None:
        """正文前面的各张表"""

        match group.name:
            case "fonttbl":
                self.fonts = read_fonts(group, self.codec)
            case "stylesheet":
                self.parts["styles"] = read_styles(group, self.codec)
            case "listtable":
                add_series(self.parts["numbering"], group, self.codec)
            case "listoverridetable":
                add_lists(self.parts["numbering"], group, self.codec)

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

        notes = self.parts[NOTES[kind]]
        name = str(len(notes))
        note = SubElement(notes, "note", id=name, author=author)
        Story(self, note).read_all(group)
        return Element(f"{kind}Reference", id=name)

    def plain(self, group: Group) -> str:
        """组里的字, 不管样子"""

        return plain(group, self.codec)
