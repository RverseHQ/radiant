from graphlib import TopologicalSorter
from xml.etree.ElementTree import Element, SubElement

from radiant.doc.binary import block, number
from radiant.doc.settings import OPPOSITE_TO_STYLE, SWITCHES, Settings, read_settings
from radiant.docx.styles import Styles

TITLE = 62
"""内置样式“标题”的编号, 文件里存的名字随 Word 的语言变"""

HEADINGS = range(1, 10)
"""“标题 1”到“标题 9”在样式表里的位置, 也就是大纲级别, 样式和段落另设的都不算"""

PARAGRAPH, CHARACTER = 1, 2
"""两种样式, 其余的是表格和列表样式"""


def add_paragraph_settings(parent: Element, settings: Settings) -> Element:
    """段落的设置写成 pPr"""

    element = SubElement(parent, "pPr")
    numbered = SubElement(element, "numPr")
    for name, owner in (("pStyle", element), ("ilvl", numbered)):
        if name in settings:
            SubElement(owner, name, val=str(settings[name]))
    if "outlineLvl" in settings and settings.get("pStyle") not in HEADINGS:
        SubElement(element, "outlineLvl", val=str(settings["outlineLvl"]))
    if "numId" in settings:
        n = settings["numId"]
        SubElement(numbered, "numId", val=str(min(n, 0x10000 - n)))  # 负数也是这个列表, 只是缩进不跟着它
    return element


def add_run_settings(parent: Element, settings: Settings, fonts: list[str], styles: Styles, style: str) -> Element:
    """一段字的设置写成 rPr, style 是所在段落的样式, 或样式继承的样式"""

    element = SubElement(parent, "rPr")
    if "rStyle" in settings:
        SubElement(element, "rStyle", val=str(settings["rStyle"]))
    if settings.get("font", len(fonts)) < len(fonts):
        SubElement(element, "rFonts", ascii=fonts[settings["font"]])
    for name in SWITCHES:
        if name in settings:
            is_on = settings[name]
            if is_on == OPPOSITE_TO_STYLE:
                is_on = name not in styles.switches(parent, style)
            SubElement(element, name, val=str(int(is_on)))
    return element


def read_styles(data: bytes, fonts: list[str]) -> Element:
    """样式表"""

    contents, bases = {}, {}
    at = 2 + number(data[:2])
    for n in range(number(data[2:4])):
        content = block(data, at)
        at += 2 + len(content)
        if content:
            contents[n] = content
            bases[n] = [number(content[2:4]) >> 4]

    root = Element("styles")
    head = number(data[4:6])
    for n in TopologicalSorter(bases).static_order():  # 开关可能和继承的相反, 所以先读被继承的
        if n in contents:
            root.append(read_style(str(n), contents[n], head, fonts, Styles(root)))
    return root


def read_style(name: str, data: bytes, head: int, fonts: list[str], styles: Styles) -> Element:
    """一个样式: 固定长度的开头, 名字, 段落样式才有的一串段落设置, 一串文字设置"""

    builtin, kind, count = (number(data[at : at + 2]) for at in (0, 2, 4))
    kind, base = kind & 0xF, str(kind >> 4)
    element = Element("style", styleId=name)
    SubElement(element, "name", val="Title" if builtin & 0xFFF == TITLE else "")
    SubElement(element, "basedOn", val=base)

    at = head + len(block(data, head, unit=2)) + 4
    contents = []
    for _ in range(count & 0xF):
        content = block(data, at)
        contents.append(content)
        at += 2 + len(content) + len(content) % 2

    if kind == PARAGRAPH and contents:
        settings = read_settings(contents.pop(0)[2:])  # 前两个字节是样式自己
        if int(name) in HEADINGS:
            settings["outlineLvl"] = int(name) - 1
        add_paragraph_settings(element, settings)
    if kind in (PARAGRAPH, CHARACTER) and contents:
        add_run_settings(element, read_settings(contents[0]), fonts, styles, base)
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
