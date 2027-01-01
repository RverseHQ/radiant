from collections.abc import Iterator
from xml.etree.ElementTree import Element

from radiant.docx.fields import PAGE
from radiant.docx.formulas import spelled_out
from radiant.markdown import BR, IMAGE
from radiant.symbols import symbol, symbols

DOT = {"0", "1", ".05pt"}
"""旧式图形的长宽都是这样, 就只是一个点。不带单位的是所在那一组的坐标"""

POINT = 12700
"""新式图形的长宽按这个单位算是一磅"""


def runs(parent: Element, deleted: bool = False) -> Iterator[tuple[Element, bool]]:
    """依次给出段落里的 run, 也就是样子相同的一串字, 和它是不是在修订里被删掉"""

    for element in parent:
        match element.tag:
            case "r":
                yield element, deleted
            case "pPr":
                pass
            case "fldSimple" if PAGE.match(element.get("instr", "")):
                pass
            case "d" | "nary":
                yield from runs(spelled_out(element), deleted)
            case "del" | "moveFrom":
                yield from runs(element, deleted=True)
            case _:
                yield from runs(element, deleted)


def contents(parent: Element) -> Iterator[Element]:
    """依次给出 run 里的每个元素, 不进文本框"""

    for element in parent:
        match element.tag:
            case "rPr" | "shapetype":
                pass
            case "shape" | "rect" | "roundrect" | "group" | "anchor" | "inline" if is_unseen(element):
                pass
            case "AlternateContent":  # 同一样东西的新旧两种写法, 只读第一种
                yield from contents(element[0])
            case "txbxContent":
                yield element
            case "t" if len(element):  # 套模板导出的文件常把换行直接写在字中间
                yield element
                for mark in element:
                    yield mark
                    rest = Element("t", element.attrib)
                    rest.text = mark.tail
                    yield rest
            case _:
                yield element
                if len(element):
                    yield from contents(element)


def is_unseen(drawing: Element) -> bool:
    """图形藏起来了, 或小得只是一个点。电子印章和水印用这种图形存数据"""

    extent, about = drawing.find("extent"), drawing.find("docPr")
    if extent is not None and about is not None:  # 新的写法, 大小的单位是 12700 分之一磅
        return max(int(extent.get("cx", 0)), int(extent.get("cy", 0))) < POINT

    look = dict(setting.split(":", 1) for setting in drawing.get("style", "").split(";") if ":" in setting)
    return look.get("visibility") == "hidden" or DOT >= {look.get("width"), look.get("height")}


def character(element: Element, font: str, spaces: str) -> str:
    """用这种字体写的一个元素看上去是什么字, 看不见的是空串"""

    match element.tag:
        case "t" | "delText":
            text = element.text or ""
            if element.get("space", spaces) != "preserve":  # 没说要保留, 首尾的空白就只是 XML 的排版, 中文空格不算
                text = text.strip(" \t\r\n")
            return symbols(font, text.replace("\n", " "))
        case "sym":
            return symbol(element.get("font", ""), int(element.attrib["char"], 16))
        case "symEx":  # 表情, 旁边备用的写法才是普通的字
            return chr(int(element.attrib["char"], 16))
        case "tab" | "ptab":
            return "\t"
        case "br" | "cr":
            return BR
        case "noBreakHyphen":
            return "-"
        case "pic" | "chart" | "relIds" | "textpath":  # 后两个是智能图形和艺术字
            return IMAGE
        case "imagedata" if element.get("id"):  # 旧式图片, 没有编号的只是形状的填充
            return IMAGE
    return ""


def settings(run: Element) -> Element | None:
    """run 的设置, 公式的有两份, 后一份才是平常的"""

    looks = run.findall("rPr")
    return looks[-1] if looks else None
