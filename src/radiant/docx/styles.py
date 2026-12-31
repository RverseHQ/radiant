import re
from typing import NamedTuple
from xml.etree.ElementTree import Element

from radiant.package import find, switch, value

HEADING = re.compile(r"(?:heading|标题) ([1-9])", re.IGNORECASE)
"""内置的标题样式, 级别由名字定, 有的软件不另写大纲级别"""

STRIKES = {"strike", "dstrike"}
"""单删除线和双删除线"""

CAPITALS = {"caps", "smallCaps"}
"""全部大写, 和小写写成小一号的大写"""

SWITCHES = {"vanish", *CAPITALS, *STRIKES}
"""影响读出什么的开关设置"""

NOTICED = {"rStyle", "rFonts", "vertAlign", *SWITCHES}
"""一段字的设置里要看的几样"""

BODY = 9
"""正文的大纲级别, 0 到 8 是标题"""


class Look(NamedTuple):
    """一段字的样子"""

    switches: set[str]
    """打开了的开关设置"""
    font: str
    """西文字体, 符号字体设在这里"""
    is_raised: bool
    """是上标"""


class Styles:
    """样式表。同一个设置, 直接写的优先, 其次是样式, 再次是样式继承的样式"""

    def __init__(self, root: Element) -> None:
        self.styles = {style.get("styleId"): style for style in root.findall("style")}
        defaults = [style for style in root.findall("style[@type='paragraph']") if style.get("default") in ("1", "true", "on")]
        self.default = defaults[0].get("styleId") if defaults else None
        """没写样式的段落用的样式"""
        self.switched_by_default = {setting.tag for setting in root.iterfind("docDefaults/rPrDefault/rPr/*") if switch(setting)}
        """整份文档默认打开的开关"""
        self.headings = {
            name: int(heading[1]) - 1
            for name, style in self.styles.items()
            if (heading := HEADING.fullmatch(value(style, "name") or ""))
        }
        """内置的标题样式的大纲级别"""
        self.inherited: dict[tuple[str | None, str], Element | None] = {}
        """查过的结果, 同样的设置会查上万次"""
        self.looks: dict[tuple[object, ...], Look] = {}
        """见过的各种样子, 一份文档里几千段字往往只有几种"""
        self.switched: dict[tuple[str | None, str | None], set[str]] = {}
        """run 的样式和段落的样式一起打开了哪些开关"""

    def inherit(self, style: str | None, path: str) -> Element | None:
        """样式里的设置, 自己没有就看它继承的样式"""

        if (style, path) not in self.inherited:
            found = (find(self.styles[name], path) for name in self.lineage(style))
            self.inherited[style, path] = next((setting for setting in found if setting is not None), None)
        return self.inherited[style, path]

    def of(self, about: Element) -> str | None:
        """段落的样式, about 是段落的设置"""

        style = value(about.find("pStyle"))
        return style if style in self.styles else self.default

    def lineage(self, style: str | None) -> list[str | None]:
        """样式自己, 和它一层层继承的样式, 有的文件里绕成了圈"""

        line = []
        while style in self.styles and style not in line:
            line.append(style)
            style = value(self.styles[style], "basedOn")
        return line

    def level(self, about: Element, style: str | None) -> int:
        """段落的大纲级别。用内置标题样式的段落, 自己另写的不算"""

        own = value(about.find("outlineLvl"))
        if own and style not in self.headings:
            return int(own)

        for name in self.lineage(style):
            level = self.headings.get(name, value(self.styles[name], "pPr/outlineLvl"))
            if level is not None:
                return int(level)
        return BODY

    def look(self, settings: Element | None, style: str | None) -> Look:
        """一段字的样子, settings 是它自己的设置, style 是所在段落的样式"""

        noticed = [] if settings is None else [setting for setting in settings if setting.tag in NOTICED]
        key = style, *[(setting.tag, setting.get("val"), setting.get("ascii")) for setting in noticed]
        if key not in self.looks:
            own = {setting.tag: setting for setting in noticed}
            self.looks[key] = Look(self.switches(own, style), self.font(own, style), self.is_raised(own, style))
        return self.looks[key]

    def font(self, own: dict[str, Element], style: str | None) -> str:
        """西文字体, 自己写明的优先, 其次是文字的样式和段落的样式"""

        fonts = own.get("rFonts")
        if fonts is None or not fonts.get("ascii"):
            found = (self.inherit(layer, "rPr/rFonts") for layer in (value(own.get("rStyle")), style))
            fonts = next((setting for setting in found if setting is not None), None)
        return "" if fonts is None else fonts.get("ascii", "")

    def is_raised(self, own: dict[str, Element], style: str | None) -> bool:
        """是不是上标, 自己写明的优先, 其次是文字的样式和段落的样式"""

        layers = value(own.get("rStyle")), style
        settings = own.get("vertAlign"), *(self.inherit(layer, "rPr/vertAlign") for layer in layers)
        return value(next((setting for setting in settings if setting is not None), None)) == "superscript"

    def switches(self, own: dict[str, Element], style: str | None) -> set[str]:
        """打开了哪些开关设置, 自己写明的优先"""

        styles = value(own.get("rStyle")), style
        if styles not in self.switched:
            on = self.switched_by_default & SWITCHES
            for layer in styles:  # 文字的样式和段落的样式都改了默认的, 就又改回来
                on = on ^ {name for name in SWITCHES if self.flips(layer, name)}
            self.switched[styles] = on
        written = SWITCHES & own.keys()
        return self.switched[styles] - written | {name for name in written if switch(own[name])}

    def flips(self, style: str | None, name: str) -> bool:
        """样式里的开关是不是和整份文档默认的相反"""

        setting = self.inherit(style, f"rPr/{name}")
        return setting is not None and switch(setting) != (name in self.switched_by_default)
