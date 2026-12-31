from itertools import batched
from xml.etree.ElementTree import Element, SubElement

from radiant.doc.binary import block, number
from radiant.doc.drawings import PICTURE, drawings
from radiant.doc.notes import MARKS, read_notes
from radiant.doc.numbering import read_numbering
from radiant.doc.settings import read_settings
from radiant.doc.story import Stories
from radiant.doc.styles import read_fonts, read_styles
from radiant.doc.text import Text
from radiant.docx.styles import Styles

MARGINS = (
    ("headerReference", "even"),
    ("headerReference", "default"),
    ("footerReference", "even"),
    ("footerReference", "default"),
    ("headerReference", "first"),
    ("footerReference", "first"),
)
"""每一节的页眉页脚依次是这六种"""


class Package:
    """把 .doc 翻译成 docx 的各个部件, 只写读法会看的元素"""

    def __init__(self, data: bytes) -> None:
        self.text = Text(data)
        fonts = read_fonts(self.text.table("fonts"))
        styles = read_styles(self.text.table("styles"), fonts)
        self.stories = Stories(self.text, fonts, Styles(styles))
        self.add_drawings()
        self.parts = {kind: read_notes(kind, self.text, self.stories) for kind in MARKS}
        self.parts |= {"styles": styles, "numbering": read_numbering(self.text), "settings": self.settings()}

        self.linked: dict[str, tuple[str, str]] = {}
        self.margins: dict[str, tuple[int, int]] = {}
        """各个页眉页脚从哪里到哪里"""
        self.add_sections()
        self.root = Element("document")
        self.stories.fill(SubElement(self.root, "body"), 0, self.text.starts["footnotes"])

    def part(self, kind: str) -> Element:
        """某一种部件, 没用到就是空的"""

        return self.parts[kind]

    def parse(self, path: str) -> Element:
        """一个页眉或页脚"""

        return self.stories.fill(Element("margin"), *self.margins[path])

    def settings(self) -> Element:
        """整份文档的设置"""

        root = Element("settings")
        SubElement(root, "evenAndOddHeaders", val=str(self.text.table("options")[0] & 1))
        return root

    def add_drawings(self) -> None:
        """把正文和页眉页脚里的图形放到锚点上, 连同文本框里的字"""

        found = drawings(self.text.table("drawings"))
        for story, marks, texts in (("body", "drawing_marks", "boxes"), ("margins", "margin_drawing_marks", "margin_boxes")):
            boxes = self.text.ranges(texts)
            for mark, about in zip(*self.text.places(marks)):
                drawing = Element("drawing")
                self.stories.anchor(self.text.starts[story] + mark, drawing)
                for thing in found.get(number(about[:4]), ()):
                    if thing == PICTURE:
                        SubElement(drawing, "pic")
                    else:
                        self.stories.fill(SubElement(drawing, "txbxContent"), *boxes[thing - 1])

    def add_sections(self) -> None:
        """每一节的设置和页眉页脚, 页眉页脚空着就是和上一节相同"""

        main = self.text.main
        ends, details = self.text.places("sections")
        margins = [*batched(self.text.ranges("margins")[6:], 6)]  # 前六个是注上面的分隔线
        margins += [()] * len(details)
        for n, (end, about, places) in enumerate(zip(ends[1:], details, margins)):
            section = self.stories.sections[min(end, self.text.starts["footnotes"])] = Element("sectPr")
            settings = read_settings(block(main, number(about[2:6])))
            SubElement(section, "titlePg", val=str(settings.get("titlePg", 0)))
            for (tag, kind), (start, stop) in zip(MARGINS, places):
                if start < stop:
                    path = f"{kind} {tag} {n}"
                    self.linked[path] = tag, path
                    self.margins[path] = start, stop
                    SubElement(section, tag, type=kind, id=path)
