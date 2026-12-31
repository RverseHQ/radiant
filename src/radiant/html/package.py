import re
from html.entities import html5
from xml.etree.ElementTree import Element, SubElement

from radiant.html.builder import NOTES, Builder
from radiant.html.conditions import choose
from radiant.html.css import Settings, Sheet
from radiant.html.lists import Lists

STYLE = re.compile(r"<style\b[^>]*>(.*?)</style", re.IGNORECASE | re.DOTALL)
"""一段样式表"""

HTML = re.compile(r"<html\b", re.IGNORECASE)
"""网页从这里开始, 写在前面的看不见"""

BODY = re.compile(r"<body\b", re.IGNORECASE)

ENTITY = re.compile("&([a-zA-Z][a-zA-Z0-9]*)")
ENTITIES = {name.rstrip(";") for name in html5}
"""实体的名字。标准库见到开头像的就认, &lt5 也当成小于号, Word 要整个对上"""

MARGINS = {
    "mso-even-header": ("headerReference", "even"),
    "mso-header": ("headerReference", "default"),
    "mso-first-header": ("headerReference", "first"),
    "mso-even-footer": ("footerReference", "even"),
    "mso-footer": ("footerReference", "default"),
    "mso-first-footer": ("footerReference", "first"),
}
"""页面设置里的几种页眉页脚"""


class Package:
    """把网页翻译成 docx 的各个部件"""

    def __init__(self, source: str, others: list[str]) -> None:
        """others 是同一份文件里的其他网页, Word 把页眉页脚存在那里"""

        source = choose(source)
        self.sheet = Sheet("\n".join(STYLE.findall(source)))
        self.lists = Lists(self.sheet)
        page = self.build(source)
        elsewhere: dict[str, Element] = {}
        for other in others:
            elsewhere |= self.build(choose(other)).margins

        self.parts = {"numbering": self.lists.root, "styles": Element("styles"), **page.notes}
        self.parts["settings"] = settings = Element("settings")
        if self.sheet.special.get("@page", {}).get("mso-facing-pages") == "yes":
            SubElement(settings, "evenAndOddHeaders")
        for mark in page.references:  # 找不到内容的注, Word 当成空的
            notes = self.parts[NOTES[mark.tag.removesuffix("Reference")]]
            if all(note.get("id") != mark.get("id") for note in notes):
                SubElement(notes, "note", id=mark.get("id", ""), author="")

        self.linked: dict[str, tuple[str, str]] = {}
        self.margins: dict[str, Element] = {}
        self.root = Element("document")
        self.root.append(page.body)
        for n, (_, page_settings) in reversed([*enumerate(page.pages)]):
            section = self.add_section(page_settings, page.margins, elsewhere)
            if n + 1 == len(page.pages):
                page.body.append(section)
            else:
                ending = Element("p")
                SubElement(ending, "pPr").append(section)
                page.body.insert(page.pages[n + 1][0], ending)

    def part(self, kind: str) -> Element:
        """某一种部件, 没用到就是空的"""

        return self.parts[kind]

    def parse(self, path: str) -> Element:
        """一个页眉或页脚"""

        return self.margins[path]

    def build(self, source: str) -> Builder:
        """读一个网页"""

        source = ENTITY.sub(lambda entity: entity[0] if entity[1] in ENTITIES else f"&amp;{entity[1]}", source)
        start = HTML.search(source)
        builder = Builder(self.sheet, self.lists, has_body=BODY.search(source) is not None)
        builder.feed(source[start.start() :] if start else source)
        builder.close()
        return builder

    def add_section(self, settings: Settings, here: dict[str, Element], elsewhere: dict[str, Element]) -> Element:
        """一节的页面设置, 写着网址的页眉页脚在其他网页里"""

        section = Element("sectPr")
        SubElement(section, "titlePg", val=str(int(settings.get("mso-title-page") == "yes")))
        for name, (tag, kind) in MARGINS.items():
            *address, piece = settings.get(name, "").split() or [""]
            margin = (elsewhere if address else here).get(piece)
            if margin is not None:
                path = str(len(self.margins))
                self.margins[path] = margin
                self.linked[path] = tag, path
                SubElement(section, tag, type=kind, id=path)
        return section
