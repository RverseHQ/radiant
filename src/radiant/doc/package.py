from itertools import batched
from xml.etree.ElementTree import Element, SubElement

from radiant.doc.binary import number
from radiant.doc.compound import streams
from radiant.doc.drawings import PICTURE, is_dot
from radiant.doc.notes import MARKS, read_notes
from radiant.doc.numbering import read_numbering
from radiant.doc.numbering95 import Lists
from radiant.doc.story import Stories
from radiant.doc.styles import read_fonts, read_styles
from radiant.doc.text import Text
from radiant.doc.word2 import Text2
from radiant.doc.word95 import Text95
from radiant.docx.styles import Styles
from radiant.errors import EncryptedError, UnsupportedError

MARGINS = (
    ("headerReference", "even"),
    ("headerReference", "default"),
    ("footerReference", "even"),
    ("footerReference", "default"),
    ("headerReference", "first"),
    ("footerReference", "first"),
)
"""每一节的页眉页脚依次是这六种"""

WORD_6, WORD_97 = 100, 0xBF
"""从这两个版本起格式变过。Word 97 写的是 0xC1, 但说读得懂 0xBF 的程序就读得了它, 有的软件就这样写"""

WORD_2 = b"\xdb\xa5", b"\x9b\xa5"
"""Word 2 和 Word 1 文件的开头, 那时整个文件就是正文"""


class Package:
    """把 .doc 翻译成 docx 的各个部件, 只写读法会看的元素"""

    def __init__(self, files: dict[str, bytes]) -> None:
        self.text = open_text(files)
        fonts = read_fonts(self.text.table("fonts"))
        styles = read_styles(self.text.table("styles"), fonts)
        self.stories = Stories(self.text, fonts, Styles(styles))
        if isinstance(self.text, Text95):
            lists = Lists(self.text)
            self.stories.paragraphs = lists.number(self.stories.paragraphs)
            numbering = lists.root
        else:
            numbering = read_numbering(self.text)
        self.add_drawings()
        self.parts = {kind: read_notes(kind, self.text, self.stories) for kind in MARKS}
        self.parts |= {"styles": styles, "numbering": numbering, "settings": self.settings()}

        self.linked: dict[str, tuple[str, str]] = {}
        self.margins: dict[str, tuple[int, int]] = {}
        """各个页眉页脚从哪里到哪里"""
        self.add_sections()
        self.root = Element("document", space="preserve")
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

        found = self.text.drawings()
        for story, marks, texts in (("body", "drawing_marks", "boxes"), ("margins", "margin_drawing_marks", "margin_boxes")):
            boxes = self.text.ranges(texts)
            for mark, about in zip(*self.text.places(marks)):
                if len(about) >= 20 and is_dot(about[4:20]):  # Word 95 没有写大小
                    continue
                drawing = Element("drawing")
                self.stories.anchor(self.text.starts[story] + mark, drawing)
                for thing in found.get(number(about[:4]), ()):
                    if thing == PICTURE:
                        SubElement(drawing, "pic")
                    else:
                        self.stories.fill(SubElement(drawing, "txbxContent"), *boxes[thing - 1])

    def add_sections(self) -> None:
        """每一节的设置和页眉页脚, 页眉页脚空着就是和上一节相同"""

        ends, details = self.text.places("sections")
        margins = [*batched(self.text.ranges("margins")[6:], 6)]  # 前六个是注上面的分隔线
        margins += [()] * len(details)
        for n, (end, about, places) in enumerate(zip(ends[1:], details, margins)):
            settings = self.text.read_section(end, about)
            section = self.stories.sections[min(end, self.text.starts["footnotes"])] = Element("sectPr")
            SubElement(section, "titlePg", val=str(settings.get("titlePg", 0)))
            for (tag, kind), (start, stop) in zip(MARGINS, places):
                if start < stop:
                    path = f"{kind} {tag} {n}"
                    self.linked[path] = tag, path
                    self.margins[path] = start, stop
                    SubElement(section, tag, type=kind, id=path)


def open_files(data: bytes) -> dict[str, bytes]:
    """里面的各个文件, 主要的是 worddocument"""

    files = {"worddocument": data} if data.startswith(WORD_2) else streams(data)
    if "encryptedpackage" in files or "\tdrmcontent" in files:  # 后一种要在权限服务器上登录
        raise EncryptedError("文件有密码")
    if "worddocument" not in files:
        raise UnsupportedError("是旧版 Office 格式, 不是 Word 文档")
    return files


def open_text(files: dict[str, bytes]) -> Text:
    """按版本选读法"""

    main = files["worddocument"]
    if main[11] & 1:
        raise EncryptedError("文件有密码")
    version = number(main[2:4])
    return Text(files) if version >= WORD_97 else Text95(files) if version >= WORD_6 else Text2(files)
