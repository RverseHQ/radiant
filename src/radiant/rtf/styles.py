from xml.etree.ElementTree import Element, SubElement

from radiant.rtf.fonts import plain
from radiant.rtf.groups import Group, Word

LOOKS = {"strike": "strike", "striked": "dstrike", "v": "vanish"}
"""影响读出什么的文字设置, 和它们在 docx 里的名字"""

LAYOUTS = {"s": "pStyle", "outlinelevel": "outlineLvl", "ls": "numId", "ilvl": "ilvl"}
"""影响读出什么的段落设置, 和它们在 docx 里的名字"""

type Settings = dict[str, int]
"""一串设置, 名字同 docx"""


def add_run_settings(parent: Element, settings: Settings) -> Element:
    """一段字的设置写成 rPr"""

    element = SubElement(parent, "rPr")
    for name in LOOKS.values():
        if name in settings:
            SubElement(element, name, val=str(settings[name]))
    return element


def add_paragraph_settings(parent: Element, settings: Settings) -> Element:
    """段落的设置写成 pPr"""

    element = SubElement(parent, "pPr")
    numbered = SubElement(element, "numPr")
    for name in LAYOUTS.values():
        if name in settings:
            SubElement(numbered if name in ("numId", "ilvl") else element, name, val=str(settings[name]))
    return element


def read_styles(group: Group, codec: str) -> Element:
    """样式表"""

    root = Element("styles")
    for style in group:
        if isinstance(style, Group):
            words = {item.name: 1 if item.number is None else item.number for item in style if isinstance(item, Word)}
            if words.keys() & {"cs", "ds", "ts"}:  # 只有段落样式, 文字样式的设置都直接写在字上
                continue
            element = SubElement(root, "style", styleId=str(words.get("s", 0)))
            SubElement(element, "name", val=plain(style, codec).strip().rstrip(";"))
            SubElement(element, "basedOn", val=str(words.get("sbasedon", "")))
            add_paragraph_settings(
                element, {name: words[word] for word, name in LAYOUTS.items() if word in words and word != "s"}
            )
            add_run_settings(element, {name: words[word] for word, name in LOOKS.items() if word in words})
    return root
