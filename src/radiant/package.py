import posixpath
from collections.abc import Callable, Container
from typing import Protocol
from xml.etree.ElementTree import Element, SubElement, TreeBuilder
from xml.parsers.expat import ParserCreate

from radiant.errors import UnsupportedError

LOCAL_NAMES: dict[str, str] = {}
"""带命名空间前缀的名字 -> 去掉前缀的, 见过的都记着"""


class Parts(Protocol):
    """一份文档的各个部件, 不管原来存成什么格式"""

    root: Element
    """主部件"""
    linked: dict[str, tuple[str, str]]
    """主部件引用的其他部件: 引用编号 -> (种类, 路径)"""

    def part(self, kind: str) -> Element:
        """主部件引用的某一种部件, 没用到就是空的"""
        ...

    def parse(self, path: str) -> Element:
        """某个路径上的部件"""
        ...


class Translated:
    """从别的格式翻译成 docx 的部件, 只写读法会看的元素"""

    def __init__(self) -> None:
        self.root = Element("document", space="preserve")
        self.linked: dict[str, tuple[str, str]] = {}
        self.parts: dict[str, Element] = {}
        self.margins: dict[str, Element] = {}
        """各个页眉页脚"""

    def part(self, kind: str) -> Element:
        """某一种部件, 没用到就是空的"""

        return self.parts.setdefault(kind, Element(kind))

    def parse(self, path: str) -> Element:
        """一个页眉或页脚"""

        return self.margins[path]

    def add_margin(self, section: Element, tag: str, kind: str) -> Element:
        """给一节加一个空的页眉或页脚"""

        path = str(len(self.margins))
        self.linked[path] = tag, path
        SubElement(section, tag, type=kind, id=path)
        self.margins[path] = Element("margin")
        return self.margins[path]


class Package:
    """Office 文件由很多 XML 部件拼成, 正文、样式、工作表等各是一个"""

    def __init__(self, paths: Container[str], load: Callable[[str], Element]) -> None:
        self.paths = paths
        self.load = load
        main = next((path for kind, path in self.links("").values() if kind == "officeDocument"), "")
        if not main:
            raise UnsupportedError("不是 Word 或 Excel 文档")
        if main.endswith(".bin"):
            raise UnsupportedError("是 .xlsb 格式")

        self.root = self.parse(main)
        self.linked = self.links(main)
        """主部件引用的其他部件"""

    def parse(self, path: str) -> Element:
        """某个路径上的部件"""

        return self.load(path)

    def links(self, path: str) -> dict[str, tuple[str, str]]:
        """一个部件引用的其他部件: 引用编号 -> (种类, 路径)"""

        folder, name = posixpath.split(path)
        rels = posixpath.join(folder, "_rels", f"{name}.rels")
        if rels not in self.paths:
            return {}

        links = {}
        for link in self.parse(rels):
            kind = link.attrib["Type"].rpartition("/")[2]
            target = posixpath.normpath(posixpath.join("/", folder, link.attrib["Target"]))
            links[link.attrib["Id"]] = kind, target.lstrip("/")
        return links

    def part(self, kind: str, owner: str = "") -> Element:
        """某个部件引用的某一种部件, 没用到就是空的. 不写 owner 就是主部件引用的"""

        links = self.links(owner) if owner else self.linked
        paths = [path for linked_kind, path in links.values() if linked_kind == kind]
        return self.parse(paths[0]) if paths else Element(kind)


def parse_xml(data: bytes) -> Element:
    """解析并去掉命名空间, 这样过渡版和严格版 OOXML 读法相同. 解析时就去掉比建好树再逐个改名快一倍"""

    names = LOCAL_NAMES.copy()  # expat 写名字前先查这个表, 没有的就原样添进去
    known = len(names)
    builder = TreeBuilder()
    parser = ParserCreate(intern=names)
    parser.buffer_text = True
    parser.StartElementHandler = builder.start
    parser.EndElementHandler = builder.end
    parser.CharacterDataHandler = builder.data
    parser.Parse(data, True)
    if len(names) == known:
        return builder.close()

    # 有没见过的名字, 记下来重读一遍. 声明命名空间的 xmlns:r 不能变成 r, 那是单元格的位置
    LOCAL_NAMES.update({name: name if name.startswith("xmlns") else name.rpartition(":")[2] for name in names})
    return parse_xml(data)


def find(element: Element, path: str) -> Element | None:
    """和 element.find 结果相同, 但标准库遇到 a/b 这种路径会慢几倍"""

    if "/" not in path:
        return element.find(path)

    step, _, rest = path.partition("/")
    for child in element.findall(step):  # 公式的 run 有两个 rPr, 所以每个都要看
        found = find(child, rest)
        if found is not None:
            return found
    return None


def value(element: Element | None, path: str = "") -> str | None:
    """元素自己或它下级的 val 属性, OOXML 的设置大多写在这里"""

    if path and element is not None:
        element = find(element, path)
    return None if element is None else element.get("val")


def switch(element: Element | None, path: str = "") -> bool:
    """开关设置, 只写元素不写 val 就是打开"""

    if path and element is not None:
        element = find(element, path)
    return element is not None and element.get("val") not in ("0", "false", "off")
