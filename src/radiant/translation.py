from xml.etree.ElementTree import Element, SubElement

KINDS = "styles", "numbering", "settings", "footnotes", "endnotes", "comments"
"""正文以外, 读法会看的几种部件"""


class Translation:
    """从别的格式翻译成 docx 的一份文档, 只有读法会看的部件和元素"""

    def __init__(self) -> None:
        self.root = Element("document", space="preserve")
        self.parts = {kind: Element(kind) for kind in KINDS}
        self.linked: dict[str, tuple[str, str]] = {}
        self.margins: dict[str, Element] = {}
        """各个页眉页脚"""

    def part(self, kind: str) -> Element:
        """某一种部件, 没用到就是空的"""

        return self.parts[kind]

    def parse(self, path: str) -> Element:
        """一个页眉或页脚"""

        return self.margins[path]

    def add_margin(self, section: Element, tag: str, kind: str, content: Element) -> None:
        """给一节加上页眉或页脚"""

        path = str(len(self.margins))
        self.margins[path] = content
        self.linked[path] = tag, path
        SubElement(section, tag, type=kind, id=path)
