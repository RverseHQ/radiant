from base64 import b64decode
from xml.etree.ElementTree import Element

from radiant.doc.numbering import FORMATS
from radiant.doc.story import add_form
from radiant.package import value

RENAMED = {
    "listDef": "abstractNum",
    "list": "num",
    "ilst": "abstractNumId",
    "nfc": "numFmt",
    "listStyleLink": "numStyleLink",
    "listPr": "numPr",
    "ilfo": "numId",
    "vmerge": "vMerge",
    "hmerge": "hMerge",
    "footnote": "footnoteReference",
    "endnote": "endnoteReference",
    "hdr": "headerReference",
    "ftr": "footerReference",
}
"""同样的东西, 后来改了名字的元素"""

RENAMED_ATTRIBUTES = {"listDefId": "abstractNumId", "ilfo": "numId"}
"""同样的东西, 后来改了名字的属性"""

ANNOTATIONS = {"Word.Insertion": "ins", "Word.Deletion": "del", "Word.Comment": "commentReference"}
"""修订和批注共用一个元素, 靠种类区分"""

CONTENTS = {
    "footnoteReference": "footnotes",
    "endnoteReference": "endnotes",
    "commentReference": "comments",
    "headerReference": "",
    "footerReference": "",
}
"""内容直接写在引用它的地方的元素, 和内容后来归到哪个部件"""

FORM_HEAD = b"\0\0\0\0\6\0"
"""表单域的数据在 .doc 里前面还有这么多, 说明自己有多长"""


class Package:
    """Word 2003 XML: 全部内容写在一棵树里, 元素和 docx 几乎一样, 改成 docx 的名字和位置"""

    def __init__(self, root: Element) -> None:
        self.root = root
        self.linked: dict[str, tuple[str, str]] = {}
        self.moved: dict[str, Element] = {}
        """挪出来的页眉页脚和注, 按编号找"""
        self.parts = {kind: Element(kind) for kind in CONTENTS.values()}
        for kind, tag in (("styles", "styles"), ("numbering", "lists"), ("settings", "docPr")):
            self.parts[kind] = next(root.iterfind(tag), Element(kind))

        for element in list(root.iter()):
            self.rename(element)
            if element.tag in CONTENTS:
                self.move(element)
        for body in root.iter("body"):
            body.extend(section for section in body.findall("sect/sectPr"))  # 每一节包了一层, 设置写在那一层的最后

    def part(self, kind: str) -> Element:
        """某一种部件, 没用到就是空的"""

        return self.parts[kind]

    def parse(self, path: str) -> Element:
        """一个页眉或页脚"""

        return self.moved[path]

    def rename(self, element: Element) -> None:
        """换成 docx 的名字和写法"""

        match element.tag:
            case "annotation":
                element.tag = ANNOTATIONS.get(element.get("type", ""), element.tag)
            case "nfc":
                element.set("val", FORMATS.get(int(value(element) or 0), "decimal"))
            case "suff":
                element.set("val", (value(element) or "").lower())
            case "imagedata":
                element.set("id", element.get("src", ""))
            case "fldChar" if element.find("fldData") is not None:  # 表单域的数据和 .doc 里的一样
                add_form(element, FORM_HEAD + b64decode(element.findtext("fldData") or ""))
        element.tag = RENAMED.get(element.tag, element.tag)
        for old, new in RENAMED_ATTRIBUTES.items():
            if old in element.attrib:
                element.set(new, element.attrib[old])

    def move(self, element: Element) -> None:
        """把写在原地的内容挪到单独的部件, 原地只留编号"""

        name = str(len(self.moved))
        content = self.moved[name] = Element("content", element.attrib | {"id": name})
        content.extend(element)
        self.parts[CONTENTS[element.tag]].append(content)
        self.linked[name] = element.tag, name
        kind = element.get("type", "")
        element.clear()
        element.attrib |= {"id": name, "type": "default" if kind == "odd" else kind}
