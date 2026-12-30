import re
from xml.etree.ElementTree import Element

from radiant.formats import BUILTIN, show_number, show_text
from radiant.markdown import BR, IMAGE, strike_out
from radiant.package import Package, switch, value
from radiant.symbols import symbols

ESCAPED = re.compile(r"_x([0-9A-Fa-f]{4})_")
"""XML 里写不了的字符, Excel 存成 _x000D_ 这样"""

PLAIN = Element("font")
"""什么都没设的字体"""


class Book:
    """各张工作表共用的文字、格式和字体, 知道一格看上去是什么字"""

    def __init__(self, package: Package) -> None:
        self.package = package
        self.strings = package.part("sharedStrings").findall("si")
        self.people = {person.get("id"): person.get("displayName", "") for person in package.part("person")}
        self.comments = 0
        """写过几条批注"""
        starts_1904 = any(settings.get("date1904") in ("1", "true") for settings in package.root.iter("workbookPr"))
        self.first_day = 1462 if starts_1904 else 0
        """文件里的第 0 天在 1900 年日历上是第几天"""

        styles = package.part("styles")
        codes = BUILTIN | {int(custom.attrib["numFmtId"]): custom.attrib["formatCode"] for custom in styles.iter("numFmt")}
        fonts = styles.findall("fonts/font") or [PLAIN]
        self.styles = [
            (codes.get(int(style.get("numFmtId", 0)), "General"), fonts[int(style.get("fontId", 0))])
            for style in styles.findall("cellXfs/xf")
        ] or [("General", PLAIN)]
        """每种单元格的数字格式和字体"""

    def show(self, cell: Element, hides_zero: bool) -> str:
        """一格里看到的字"""

        code, font = self.styles[int(cell.get("s", 0))]
        stored = cell.findtext("v") or ""
        formula = cell.findtext("f")
        match cell.get("t", "n"):
            case "s" if stored:
                return show_text(rich(self.strings[int(stored)], font), code)
            case "inlineStr":
                return show_text("".join(rich(item, font) for item in cell.findall("is")), code)
            case "str" if stored.startswith("=DISPIMG("):  # WPS 放在格子里的图片
                return IMAGE
            case "str":
                return _styled(show_text(plain(stored), code), font)
            case "e" if cell.get("vm") and formula is None:  # Excel 放在格子里的图片, 给旧版看的是错误值
                return IMAGE
            case "b":
                return _styled(show_text("TRUE" if stored == "1" else "FALSE", code), font)
            case "n" if stored:
                shown = "" if hides_zero and float(stored) == 0 else show_number(stored, code, self.first_day)
                return _styled(shown, font)
            case "n" if formula:  # 生成文件的软件没算结果, 只能写公式本身
                return _styled(f"={formula}", font)
        return _styled(stored, font)


def rich(item: Element, font: Element = PLAIN) -> str:
    """一段文字, 里面每一截可以有自己的字体, 没写就用整格的"""

    text = ""
    for part in item:
        match part.tag:
            case "t":
                text += _styled(plain(part.text or ""), font)
            case "r":
                own = part.find("rPr")
                text += _styled(plain(part.findtext("t", "")), font if own is None else own)
    return text


def plain(stored: str) -> str:
    """存着的文字还原成原来的字"""

    if "_x" in stored:
        stored = ESCAPED.sub(lambda match: chr(int(match[1], 16)), stored)
    return stored.replace("\r", "").replace("\n", BR)


def _styled(text: str, font: Element) -> str:
    """换上符号字体的图形, 标出删除线"""

    text = symbols(value(font, "rFont") or value(font, "name") or "", text)
    return strike_out(text) if text and switch(font, "strike") else text
