from itertools import batched, chain, repeat
from xml.etree.ElementTree import Element, SubElement

from radiant.doc.binary import number
from radiant.doc.compound import streams
from radiant.doc.drawings import PICTURE, is_dot
from radiant.doc.notes import MARKS, read_notes
from radiant.doc.numbering import read_numbering
from radiant.doc.numbering95 import Lists
from radiant.doc.story import Stories
from radiant.doc.styles import write_styles
from radiant.doc.word2 import Word2
from radiant.doc.word95 import Word95
from radiant.doc.word97 import Word97
from radiant.docx.styles import Styles
from radiant.errors import EncryptedError, UnsupportedError
from radiant.package import Translated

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

ENCRYPTED = {"encryptedpackage", "\tdrmcontent"}
"""有密码的文件里才有的, 后一种要在权限服务器上登录"""

FILES = {"worddocument", "0table", "1table", "data", *ENCRYPTED}
"""要看的各个文件"""


class Package(Translated):
    """把 .doc 里的各个文件翻译成 docx 的部件"""

    def __init__(self, files: dict[str, bytes]) -> None:
        super().__init__()
        self.word = open_word(files)
        styles = write_styles(self.word.styles, self.word.fonts)
        self.stories = Stories(self.word, Styles(styles))
        if isinstance(self.word, Word95):
            lists = Lists(self.word)
            self.stories.paragraphs = lists.number(self.stories.paragraphs)
            numbering = lists.root
        else:
            numbering = read_numbering(self.word)
        self.add_drawings()
        self.parts = {kind: read_notes(kind, self.word, self.stories) for kind in MARKS}
        self.parts |= {"styles": styles, "numbering": numbering, "settings": self.settings()}
        self.add_sections()
        self.stories.fill(SubElement(self.root, "body"), 0, self.word.starts["footnotes"])

    def settings(self) -> Element:
        """整份文档的设置"""

        root = Element("settings")
        SubElement(root, "evenAndOddHeaders", val=str(self.word.table("options")[0] & 1))
        return root

    def add_drawings(self) -> None:
        """把正文和页眉页脚里的图形放到锚点上, 连同文本框里的字"""

        found = self.word.drawings()
        for story, after, marks, texts in (
            ("body", "footnotes", "drawing_marks", "boxes"),
            ("margins", "macros", "margin_drawing_marks", "margin_boxes"),
        ):
            start, end = self.word.starts[story], self.word.starts[after]
            boxes = self.word.ranges(texts)
            for mark, about in zip(*self.word.places(marks)):
                if len(about) >= 20 and is_dot(about[4:20]):  # Word 95 没有写大小
                    continue
                if start + mark >= end:  # 坏文件里可能放在自己的文本框里
                    continue
                drawing = Element("drawing")
                self.stories.anchor(start + mark, drawing)
                for thing in found.get(number(about[:4]), ()):
                    if thing == PICTURE:
                        SubElement(drawing, "pic")
                    else:
                        self.stories.fill(SubElement(drawing, "txbxContent"), *boxes[thing - 1])

    def add_sections(self) -> None:
        """每一节的设置和页眉页脚, 页眉页脚空着就是和上一节相同"""

        margins = batched(self.word.ranges("margins")[6:], 6)  # 前六个是注上面的分隔线
        for (end, settings), places in zip(self.word.sections, chain(margins, repeat(()))):
            section = self.stories.sections[min(end, self.word.starts["footnotes"])] = Element("sectPr")
            SubElement(section, "titlePg", val=str(settings.get("titlePg", 0)))
            for (tag, kind), (start, stop) in zip(MARGINS, places):
                if start < stop:
                    self.stories.fill(self.add_margin(section, tag, kind), start, stop)


def open_files(data: bytes) -> dict[str, bytes]:
    """里面的各个文件, 主要的是 worddocument"""

    files = {"worddocument": data} if data.startswith(WORD_2) else streams(data, FILES)
    if ENCRYPTED & files.keys():
        raise EncryptedError("文件有密码")
    if "worddocument" not in files:
        raise UnsupportedError("是旧版 Office 格式, 不是 Word 文档")
    return files


def open_word(files: dict[str, bytes]) -> Word97:
    """按版本选读法"""

    main = files["worddocument"]
    if main[11] & 1:
        raise EncryptedError("文件有密码")
    version = number(main[2:4])
    return Word97(files) if version >= WORD_97 else Word95(files) if version >= WORD_6 else Word2(files)
