import re
from collections import Counter

from radiant.pdf.layout import Layouts
from radiant.pdf.lines import Line

type Look = tuple[float, bool, str]
"""字号、粗细、黑体还是楷体"""

UNTITLED = "。；，：、.;,:"
"""标题不会用这些标点结尾"""


class Headings:
    """和正文长得不一样、不比正文小的一段是标题。字越大级别越高, 和正文一样大的, 先出现的级别高"""

    def __init__(self, paragraphs: list[list[Line]], layouts: Layouts) -> None:
        self.layouts = layouts
        looks: Counter[Look] = Counter()
        for paragraph in paragraphs:
            for line in paragraph:
                if _is_text(line):
                    looks[_look(line)] += len(line.text)

        self.body = max(looks, key=lambda look: looks[look], default=(0.0, False, ""))
        """正文的样子, 也就是最常见的"""
        found = dict.fromkeys(self.rank(p[0]) for p in paragraphs if self.is_heading(p))
        self.levels = {rank: min(level, 6) for level, rank in enumerate(sorted(found, key=lambda rank: -rank[0]), 1)}

    def rank(self, line: Line) -> tuple:
        """决定级别的样子, 比正文大的只看字号"""

        look = _look(line)
        return look[:1] if look[0] > self.body[0] else look

    def is_heading(self, paragraph: list[Line]) -> bool:
        first, text = paragraph[0], paragraph[-1].text
        look = _look(first)
        return (
            look != self.body
            and look[0] >= self.body[0]
            and all(_is_text(line) and _look(line) == look for line in paragraph)
            and re.search(r"\w", text) is not None
            and text[-1] not in UNTITLED
            and self.layouts[first].offset(first) < 3 * look[0]  # 靠右的是落款
        )

    def mark(self, paragraph: list[Line]) -> str:
        """标题前面的 #, 不是标题就没有"""

        return "#" * self.levels[self.rank(paragraph[0])] + " " if self.is_heading(paragraph) else ""


def _is_text(line: Line) -> bool:
    """不是图片、表格和目录"""

    return not line.is_alone and not line.cell and not line.is_contents


def _look(line: Line) -> Look:
    kind = re.search("Hei|黑|Kai|楷", line.style.font)
    return line.style.size, line.style.bold, kind[0] if kind else ""
