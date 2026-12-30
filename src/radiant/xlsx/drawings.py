from collections.abc import Iterator
from xml.etree.ElementTree import Element

from radiant.markdown import BR, IMAGE, strike_out

LAST = 1 << 20
"""Excel 最多有这么多行"""

type Area = tuple[int, int, int, int]
"""上、左、下、右, 行列都从 1 数, 含两端"""


def read_drawings(root: Element) -> Iterator[tuple[Area, str]]:
    """浮在格子上面的东西: 盖住的范围, 和图片或文本框里的字"""

    for anchor in root:
        top, left = _corner(anchor.find("from"), (1, 1))
        bottom, right = _corner(anchor.find("to"), (LAST, LAST))
        for shape in _shapes(anchor):
            content = _text(shape) if shape.tag == "sp" else IMAGE
            if content:
                yield (top, left, bottom, right), content


def _corner(mark: Element | None, default: tuple[int, int]) -> tuple[int, int]:
    """锚点所在的行列, 文件里从 0 数"""

    if mark is None:
        return default
    return int(mark.findtext("row", "0")) + 1, int(mark.findtext("col", "0")) + 1


def _shapes(parent: Element) -> Iterator[Element]:
    """依次给出图片、图表和形状, 不管组合了几层"""

    for element in parent:
        match element.tag:
            case "pic" | "graphicFrame" | "sp":
                if not any(name.get("hidden") == "1" for name in element.iter("cNvPr")):
                    yield element
            case "AlternateContent":  # 同一样东西的新旧两种写法, 只读第一种
                yield from _shapes(element[0])
            case "grpSp":
                yield from _shapes(element)


def _text(shape: Element) -> str:
    """形状里的字, 一段一行"""

    lines = []
    for paragraph in shape.iter("p"):
        line = ""
        for run in paragraph:
            text = BR if run.tag == "br" else run.findtext("t", "")
            style = run.find("rPr")
            struck = style is not None and style.get("strike", "noStrike") != "noStrike"
            line += strike_out(text) if struck and text else text
        lines.append(line)
    return BR.join(lines).strip(BR)
