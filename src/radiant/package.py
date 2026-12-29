import posixpath
from xml.etree.ElementTree import Element, fromstring
from zipfile import ZipFile


class ReadError(Exception):
    """文件读不了, 消息说明原因"""


class Package:
    """docx 是一个压缩包, 正文、样式、页眉等各是其中一个 XML 部件"""

    def __init__(self, archive: ZipFile) -> None:
        self.archive = archive
        main = next((path for kind, path in self.links("").values() if kind == "officeDocument"), "")
        body = self.parse(main).find("body")
        if body is None:
            raise ReadError("不是 Word 文档")

        self.body = body
        self.linked = self.links(main)

    def parse(self, path: str) -> Element:
        """解析一个部件并去掉命名空间, 这样过渡版和严格版 OOXML 读法相同"""

        root = fromstring(self.archive.read(path))
        for element in root.iter():
            element.tag = element.tag.rpartition("}")[2]
            if element.attrib:
                element.attrib = {name.rpartition("}")[2]: value for name, value in element.attrib.items()}
        return root

    def links(self, path: str) -> dict[str | None, tuple[str, str]]:
        """一个部件引用的其他部件: 引用编号 -> (种类, 路径)"""

        folder, name = posixpath.split(path)
        links = {}
        for link in self.parse(posixpath.join(folder, "_rels", f"{name}.rels")):
            kind = link.get("Type", "").rpartition("/")[2]
            target = posixpath.normpath(posixpath.join("/", folder, link.get("Target", "")))
            links[link.get("Id")] = kind, target.lstrip("/")
        return links

    def part(self, kind: str) -> Element:
        """某一种部件, 文档没用到就是空的"""

        paths = [path for linked_kind, path in self.linked.values() if linked_kind == kind]
        return self.parse(paths[0]) if paths else Element(kind)

    def linked_part(self, link_id: str | None) -> Element:
        """正文按引用编号指到的部件"""

        _, path = self.linked[link_id]
        return self.parse(path)


def find(element: Element, path: str) -> Element | None:
    """和 element.find 结果相同, 但标准库遇到 a/b 这种路径会慢几倍"""

    step, _, rest = path.partition("/")
    if not rest:
        return element.find(step)

    for child in element.findall(step):  # 公式的 run 有两个 rPr, 所以每个都要看
        found = find(child, rest)
        if found is not None:
            return found
    return None


def value(element: Element | None, path: str = "") -> str | None:
    """元素自己或它下级的 val 属性, OOXML 的设置大多写在这里"""

    found = find(element, path) if element is not None and path else element
    return None if found is None else found.get("val")


def switch(element: Element | None, path: str = "") -> bool:
    """开关设置, 只写元素不写 val 就是打开"""

    found = find(element, path) if element is not None and path else element
    return found is not None and found.get("val") not in ("0", "false", "off")
