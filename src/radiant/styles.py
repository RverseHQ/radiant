from xml.etree.ElementTree import Element

from radiant.package import find, switch, value


class Styles:
    """样式表。同一个设置, 直接写的优先, 其次是样式, 再次是样式继承的样式"""

    def __init__(self, root: Element) -> None:
        self.styles = {style.get("styleId"): style for style in root.findall("style")}
        default = root.find("style[@type='paragraph'][@default='1']")
        self.default = None if default is None else default.get("styleId")
        self.inherited: dict[tuple[str | None, str], Element | None] = {}
        """查过的结果, 同样的设置会查上万次"""

    def of(self, paragraph: Element) -> str | None:
        """段落用的样式"""

        return value(paragraph, "pPr/pStyle") or self.default

    def inherit(self, style: str | None, path: str) -> Element | None:
        """样式里的设置, 自己没有就看它继承的样式"""

        if style not in self.styles:
            return None

        if (style, path) not in self.inherited:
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

    def is_on(self, run: Element, name: str, style: str | None) -> bool:
        """run 的开关设置, style 是所在段落的样式"""

        return switch(self.find(run, f"rPr/{name}", value(run, "rPr/rStyle"), style))

    def is_struck(self, run: Element, style: str | None) -> bool:
        """有单删除线或双删除线"""

        return self.is_on(run, "strike", style) or self.is_on(run, "dstrike", style)
