import re
from dataclasses import dataclass, field
from xml.etree.ElementTree import Element, SubElement

from radiant.docx.numerals import numeral
from radiant.docx.styles import STRIKES, Styles
from radiant.markdown import capitals, strike_out
from radiant.package import find, switch, value

NO_LIST = None, "0"
"""没有编号, 0 是特意去掉样式里的编号"""


@dataclass
class Tally:
    """数到了几"""

    counts: dict[str | None, dict[int, int]] = field(default_factory=dict)
    """每个系列各级的数"""
    seen: set[str | None] = field(default_factory=set)
    """出现过的列表"""


class Lists(dict[str | None, Element]):
    """按编号找列表。引用了没有定义的, Word 都当成同一个系列, 每个列表第一次用到时从一开始"""

    def __missing__(self, list_id: str | None) -> Element:
        self[list_id] = Element("num")
        for depth in range(9):
            SubElement(SubElement(self[list_id], "lvlOverride", ilvl=str(depth)), "startOverride", val="1")
        return self[list_id]


class Numbering:
    """自动编号。每个列表引用一个系列, 系列规定各级的格式, 引用同一个系列的列表接着数"""

    def __init__(self, root: Element, styles: Styles) -> None:
        self.styles = styles
        self.lists = Lists({item.get("numId"): item for item in root.findall("num")})
        self.series = {item.get("abstractNumId"): item for item in root.findall("abstractNum")}
        self.owners = self.find_owners()
        self.old = Tally()
        """修订前的编号, 删掉的段只占这里的"""
        self.new = Tally()
        """修订后的编号, 新增的段只占这里的"""

    def member(self, about: Element, style: str | None) -> tuple[str | None, int] | None:
        """段落属于哪个列表的哪一级, about 是段落的设置"""

        own = about.find("numPr")
        list_id = value(own, "numId")
        depth = value(own, "ilvl") or value(self.styles.inherit(style, "pPr/numPr/ilvl"))
        if list_id is None and self.is_owned(style):
            list_id = value(self.styles.inherit(style, "pPr/numPr/numId"))
        return None if list_id in NO_LIST else (list_id, int(depth or 0))

    def label(self, list_id: str | None, depth: int, about: Element, style: str | None) -> str:
        """段落的编号, 带上它和正文之间的空格。修订改变了编号时, 旧的划掉, 新的跟在后面"""

        revisions = {mark.tag for mark in about.iterfind("rPr/*")}
        old = "" if revisions & {"ins", "moveTo"} else self.next(self.old, list_id, depth)
        new = "" if revisions & {"del", "moveFrom"} else self.next(self.new, list_id, depth)
        if old != new:
            return strike_out(old) + new

        look = self.look(about, style, self.level(list_id, depth))
        if "vanish" in look:
            return ""
        if "caps" in look:
            new = capitals(new)
        return strike_out(new) if STRIKES & look else new

    def find_owners(self) -> dict[tuple[str | None, int], str | None]:
        """样式带来的编号, 系列里的一级只归一个样式: 这一级写明的那个, 没写就是样式表里最先用它的"""

        owners = {}
        for name in self.styles.styles:
            place = self.place(name)
            if place:
                owners.setdefault(place, name)
        for series_id, series in self.series.items():
            for level in series.findall("lvl"):
                name = value(level, "pStyle")
                if self.place(name):
                    owners[series_id, int(level.get("ilvl", 0))] = name
        return owners

    def place(self, style: str | None) -> tuple[str | None, int] | None:
        """样式用的是哪个系列的哪一级"""

        list_id = value(self.styles.inherit(style, "pPr/numPr/numId"))
        if list_id in NO_LIST:
            return None
        return value(self.lists[list_id], "abstractNumId"), int(value(self.styles.inherit(style, "pPr/numPr/ilvl")) or 0)

    def is_owned(self, style: str | None) -> bool:
        """样式带来的编号归不归它, 或它继承的样式"""

        place = self.place(style)
        return place is not None and self.owners[place] in self.styles.lineage(style)

    def look(self, about: Element, style: str | None, level: Element | None) -> set[str]:
        """编号打开了哪些开关。它的样子跟着段落标记走, 除非这一级的格式另有规定, 藏起来的段落标记不影响编号"""

        look = self.styles.look(about.find("rPr"), style).switches - {"vanish"}
        for setting in () if level is None else level.iterfind("rPr/*"):
            look = look | {setting.tag} if switch(setting) else look - {setting.tag}
        return look

    def next(self, tally: Tally, list_id: str | None, depth: int) -> str:
        """数下一个, 写成编号"""

        level = self.level(list_id, depth)
        if level is None:
            return ""

        counts = self.advance(tally, list_id, depth)
        if value(level, "numFmt") == "bullet":
            return "- "

        text = value(level, "lvlText") or ""
        all_decimal = level.find("isLgl") is not None
        for place in re.findall("%([1-9])", text):  # “第%1条”里的 %1 是第一级的编号
            upper = int(place) - 1
            n = counts.get(upper, self.start(list_id, upper))
            format = value(self.level(list_id, upper), "numFmt")
            if all_decimal and format not in ("decimalZero", "bullet", "none"):
                format = "decimal"
            text = text.replace(f"%{place}", numeral(n, format))
        return f"{text} " if text and value(level, "suff") != "nothing" else text

    def advance(self, tally: Tally, list_id: str | None, depth: int) -> dict[int, int]:
        """这一级加一, 更深的各级重新开始, 返回系列里各级的数"""

        counts = tally.counts.setdefault(value(self.lists[list_id], "abstractNumId"), {})
        if list_id not in tally.seen:
            tally.seen.add(list_id)
            for restarted in self.lists[list_id].findall("lvlOverride[startOverride]"):
                counts.pop(int(restarted.attrib["ilvl"]), None)

        for upper in range(depth):  # 跳过的级也算数过一个, 编号里没写出来也一样
            counts.setdefault(upper, self.start(list_id, upper))
        counts[depth] = counts[depth] + 1 if depth in counts else self.start(list_id, depth)

        for deeper in [other for other in counts if other > depth]:
            # lvlRestart 规定在第几级之后才重新开始, 0 是从不, 比如“条”跨章连续
            if depth < int(value(self.level(list_id, deeper), "lvlRestart") or deeper):
                del counts[deeper]
        return counts

    def level(self, list_id: str | None, depth: int) -> Element | None:
        """某一级的格式, 列表可以单独改掉系列里的"""

        override = find(self.lists[list_id], f"lvlOverride[@ilvl='{depth}']/lvl")
        if override is not None:
            return override

        series = self.series.get(value(self.lists[list_id], "abstractNumId"))
        if series is None:
            return _plain(depth)
        list_style = value(series, "numStyleLink")
        if list_style:
            return self.level(value(self.styles.inherit(list_style, "pPr/numPr/numId")), depth)
        return series.find(f"lvl[@ilvl='{depth}']")

    def start(self, list_id: str | None, depth: int) -> int:
        """某一级从几开始。列表既换掉整级的格式又另设起点时, 看新格式里的"""

        override = find(self.lists[list_id], f"lvlOverride[@ilvl='{depth}']")
        start = value(override, "lvl/start") or value(override, "startOverride") or value(self.level(list_id, depth), "start")
        return int(start or 0)


def _plain(depth: int) -> Element:
    """系列没有定义时 Word 用的格式: 每级都是 1. 2. 3."""

    level = Element("lvl")
    SubElement(level, "start", val="1")
    SubElement(level, "lvlText", val=f"%{depth + 1}.")
    return level
