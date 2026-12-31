from xml.etree.ElementTree import Element

from radiant.package import find, switch, value

STRIKES = {"strike", "dstrike"}
"""单删除线和双删除线"""

BODY = 9
"""正文的大纲级别, 0 到 8 是标题"""

SWITCHES = {"vanish", *STRIKES}
"""影响读出什么的开关设置"""


class Styles:
    """样式表。同一个设置, 直接写的优先, 其次是样式, 再次是样式继承的样式"""

    def __init__(self, root: Element) -> None:
        self.styles = {style.get("styleId"): style for style in root.findall("style")}
        self.inherited: dict[tuple[str | None, str], Element | None] = {}
        """查过的结果, 同样的设置会查上万次"""
        self.switched: dict[tuple[str | None, str | None], set[str]] = {}
        """run 的样式和段落的样式一起打开了哪些开关"""

    def inherit(self, style: str | None, path: str) -> Element | None:
        """样式里的设置, 自己没有就看它继承的样式"""

        if style not in self.styles:
            return None

        if (style, path) not in self.inherited:
            self.inherited[style, path] = None  # 有的文件里继承绕了圈, 转回来就当没有
            found = find(self.styles[style], path)
            if found is None:
                found = self.inherit(value(self.styles[style], "basedOn"), path)
            self.inherited[style, path] = found
        return self.inherited[style, path]

    def find(self, element: Element, path: str, *styles: str | None) -> Element | None:
        """段落或 run 的设置, 没有直接写就依次看各个样式"""

        found = find(element, path)
        for style in styles:
            if found is None:
                found = self.inherit(style, path)
        return found

    def level(self, paragraph: Element, style: str | None) -> int:
        """段落的大纲级别"""

        return int(value(self.find(paragraph, "pPr/outlineLvl", style)) or BODY)

    def is_struck(self, run: Element, style: str | None) -> bool:
        """有单删除线或双删除线"""

        return not STRIKES.isdisjoint(self.switches(run, style))

    def switches(self, run: Element, style: str | None) -> set[str]:
        """run 打开了哪些开关设置, style 是所在段落的样式"""

        own = {setting.tag: setting for look in run.findall("rPr") for setting in look}  # 公式的 run 有两个 rPr
        styles = value(own.get("rStyle")), style
        if styles not in self.switched:
            nothing = Element("r")
            self.switched[styles] = {name for name in SWITCHES if switch(self.find(nothing, f"rPr/{name}", *styles))}
        written = SWITCHES & own.keys()
        return self.switched[styles] - written | {name for name in written if switch(own[name])}
