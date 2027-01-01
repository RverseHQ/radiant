from xml.etree.ElementTree import Element, SubElement

from radiant.doc.binary import block, number
from radiant.doc.settings import OPPOSITE_TO_STYLE, SWITCHES, Settings, read_settings
from radiant.docx.styles import Styles

TITLE = 62
"""内置样式“标题”的编号, 文件里存的名字随 Word 的语言变"""

HEADINGS = range(1, 10)
"""“标题 1”到“标题 9”在样式表里的位置"""

SUPERSCRIPT = 1
"""上标, 平常的字是 0, 下标是 2"""

PARAGRAPH, CHARACTER = 1, 2
"""两种样式, 其余的是表格和列表样式"""


def paragraph_settings(settings: Settings) -> Element:
    """段落的设置写成 pPr"""

    element = Element("pPr")
    for name in ("pStyle", "outlineLvl"):
        if name in settings:
            SubElement(element, name, val=str(settings[name]))
    if "ilvl" in settings or "numId" in settings:
        numbered = SubElement(element, "numPr")
        if "ilvl" in settings:
            SubElement(numbered, "ilvl", val=str(settings["ilvl"]))
        if "numId" in settings:
            n = settings["numId"]
            SubElement(numbered, "numId", val=str(min(n, 0x10000 - n)))  # 负数也是这个列表, 只是缩进不跟着它
    return element


def run_settings(settings: Settings, fonts: list[str], styles: Styles, style: str) -> Element:
    """一段字的设置写成 rPr, style 是所在段落的样式, 或样式继承的样式"""

    element = Element("rPr")
    if "rStyle" in settings:
        SubElement(element, "rStyle", val=str(settings["rStyle"]))
    if settings.get("font", len(fonts)) < len(fonts):
        SubElement(element, "rFonts", ascii=fonts[settings["font"]])
    if "vertAlign" in settings:
        SubElement(element, "vertAlign", val="superscript" if settings["vertAlign"] == SUPERSCRIPT else "baseline")
    for name in SWITCHES:
        if name in settings:
            is_on = settings[name]
            if is_on == OPPOSITE_TO_STYLE:
                is_on = name not in styles.switches({setting.tag: setting for setting in element}, style)
            SubElement(element, name, val=str(int(is_on)))
    return element


def read_styles(data: bytes, fonts: list[str]) -> Element:
    """样式表"""

    contents = {}
    at = 2 + number(data[:2])
    for n in range(number(data[2:4])):
        contents[n] = block(data, at)
        at += 2 + len(contents[n])

    root = Element("styles")
    styles = Styles(root)
    head = number(data[4:6])

    def add(n: int) -> None:
        content = contents.pop(n, b"")  # 先拿走, 坏文件里继承绕了圈也停得下来
        if content:
            add(number(content[2:4]) >> 4)  # 开关可能和继承的相反, 所以先读被继承的
            element = styles.styles[str(n)] = read_style(str(n), content, head, fonts, styles)
            root.append(element)

    for n in list(contents):
        add(n)
    return root


def read_style(name: str, data: bytes, head: int, fonts: list[str], styles: Styles) -> Element:
    """一个样式: 固定长度的开头, 名字, 段落样式才有的一串段落设置, 一串文字设置"""

    builtin, kind, count = (number(data[at : at + 2]) for at in (0, 2, 4))
    kind, base = kind & 0xF, str(kind >> 4)
    element = Element("style", styleId=name)
    title = "Title" if builtin & 0xFFF == TITLE else ""
    SubElement(element, "name", val=f"heading {name}" if int(name) in HEADINGS else title)
    SubElement(element, "basedOn", val=base)

    at = head + len(block(data, head, unit=2)) + 4
    contents = []
    for _ in range(count & 0xF):
        content = block(data, at)
        contents.append(content)
        at += 2 + len(content) + len(content) % 2

    if kind == PARAGRAPH and contents:
        element.append(paragraph_settings(read_settings(contents.pop(0)[2:])))  # 前两个字节是样式自己
    if kind in (PARAGRAPH, CHARACTER) and contents:
        element.append(run_settings(read_settings(contents[0]), fonts, styles, base))
    return element


def read_fonts(data: bytes) -> list[str]:
    """字体表里的名字"""

    names = []
    at = 4
    while at < len(data):
        size = data[at]
        names.append(data[at + 40 : at + 1 + size].decode("utf-16-le", "replace").partition("\0")[0])
        at += 1 + size
    return names
