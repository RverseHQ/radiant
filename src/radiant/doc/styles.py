from xml.etree.ElementTree import Element, SubElement

from radiant.doc.settings import OPPOSITE_TO_STYLE, SWITCHES, Settings, read_settings
from radiant.doc.word97 import Style
from radiant.docx.styles import Styles

TITLE = 62
"""内置样式“标题”的编号, 文件里存的名字随 Word 的语言变"""

HEADINGS = range(1, 10)
"""“标题 1”到“标题 9”在样式表里的位置"""

SUPERSCRIPT = 1
"""上标, 平常的字是 0, 下标是 2"""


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


def write_styles(sheet: list[Style | None], fonts: list[str]) -> Element:
    """样式表写成 docx 的样子"""

    root = Element("styles")
    styles = Styles(root)
    waiting = {n: style for n, style in enumerate(sheet) if style}

    def add(n: int) -> None:
        style = waiting.pop(n, None)  # 先拿走, 坏文件里继承绕了圈也停得下来
        if style:
            add(style.base)  # 开关可能和继承的相反, 所以先写被继承的
            element = styles.styles[str(n)] = SubElement(root, "style", styleId=str(n))
            title = "Title" if style.builtin == TITLE else ""
            SubElement(element, "name", val=f"heading {n}" if n in HEADINGS else title)
            SubElement(element, "basedOn", val=str(style.base))
            element.append(paragraph_settings(read_settings(style.paragraph)))
            element.append(run_settings(read_settings(style.look), fonts, styles, str(style.base)))

    for n in [*waiting]:
        add(n)
    return root
