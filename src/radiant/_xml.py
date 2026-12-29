from xml.etree.ElementTree import Element, fromstring


def parse(data: bytes) -> Element:
    """解析 XML 并去掉命名空间, 这样过渡版和严格版 OOXML 读法相同"""

    root = fromstring(data)
    for el in root.iter():
        el.tag = el.tag.rpartition("}")[2]
        if el.attrib:
            el.attrib = {name.rpartition("}")[2]: value for name, value in el.attrib.items()}
    return root


def val(el: Element | None, path: str) -> str | None:
    """子元素的 val 属性"""

    found = None if el is None else el.find(path)
    return None if found is None else found.get("val")


def switch(el: Element | None, path: str) -> bool | None:
    """开关属性, 没写就是 None"""

    found = None if el is None else el.find(path)
    return None if found is None else found.get("val") not in ("0", "false", "off")
