from dataclasses import dataclass, replace
from functools import cached_property
from xml.etree.ElementTree import Element, SubElement

from radiant.html.css import Settings, plain

STRUCK = {"s", "strike", "del"}
"""带删除线的标签"""

CAPITALS = {"uppercase": "caps", "small-caps": "smallCaps"}
"""CSS 里两种大写的写法, 其他的写法是照原样"""


@dataclass(frozen=True)
class Look:
    """字的样子"""

    hidden: bool = False
    struck: bool = False
    raised: bool = False
    """是上标"""
    capitals: str = ""
    font: str = ""
    is_symbol: bool = False
    """是符号字体里的图形, 不是字"""
    revision: str = ""
    """修订: ins 是新增的, del 是删掉的"""

    def inside(self, tag: str, attributes: dict[str, str], settings: Settings) -> Look:
        """里面一层标签的样子"""

        changes: dict[str, object] = {}
        decoration = settings.get("text-decoration", "").lower()
        if tag in STRUCK or "line-through" in decoration:
            changes["struck"] = True
        elif decoration.startswith("none"):
            changes["struck"] = False
        if tag in ("ins", "del"):
            changes["revision"] = tag

        if "display" in settings:
            changes["hidden"] = settings["display"].lower().startswith("none")
        match settings.get("mso-hide"):
            case "all":
                changes["hidden"] = True
            case "screen":  # 只在网页里隐藏
                changes["hidden"] = self.hidden

        if tag in ("sup", "sub") or "vertical-align" in settings:
            changes["raised"] = settings.get("vertical-align", tag).lower() in ("sup", "super")

        for setting in ("text-transform", "font-variant"):
            if setting in settings:
                changes["capitals"] = CAPITALS.get(settings[setting].lower(), "")

        font = settings.get("mso-ascii-font-family") or settings.get("font-family") or attributes.get("face")
        if settings.get("mso-char-type") == "symbol":
            changes["is_symbol"] = True
            font = settings.get("mso-symbol-font-family")
        if font:
            changes["font"] = plain(font.split(",")[0].strip())
        return replace(self, **changes) if changes else self

    def write(self, parent: Element) -> None:
        """写成 rPr, 代替已经写过的"""

        for before in parent.findall("rPr"):
            parent.remove(before)
        if len(self.settings):
            parent.append(self.settings)

    @cached_property
    def settings(self) -> Element:
        """写成 docx 的样子, 样子相同的字共用"""

        about = Element("rPr")
        if self.revision:
            SubElement(about, self.revision)
        if self.hidden:
            SubElement(about, "vanish")
        if self.struck or self.revision == "del":  # 修订删掉的字, 里面再说不要删除线也没用
            SubElement(about, "strike")
        if self.raised:
            SubElement(about, "vertAlign", val="superscript")
        if self.capitals:
            SubElement(about, self.capitals)
        if self.font:
            SubElement(about, "rFonts", ascii=self.font)
        return about


PLAIN = Look()
"""普通的字"""
