import re
from collections import Counter

from radiant.lines import Line
from radiant.paragraphs import Layout

type Look = tuple[float, bool, str]
"""字号、粗细、黑体还是楷体"""


class Headings:
    """字的样子和正文不同、自成一段的是标题, 字越大级别越高, 和正文一样大的先出现的级别高"""

    def __init__(self, paragraphs: list[list[Line]], layouts: dict[tuple[int, float], Layout]) -> None:
        self.layouts = layouts
        sentences: Counter[Look] = Counter()
        phrases: Counter[Look] = Counter()
        for paragraph in paragraphs:
            counts = phrases if _is_phrase(paragraph) else sentences
            for line in paragraph:
                if not line.is_alone:
                    counts[_look(line)] += len(line.text)

        usual = max(sentences + phrases, key=lambda look: sentences[look] + phrases[look], default=(0.0,))
        self.size = usual[0]
        """正文的字号"""
        self.body = {usual} | {look for look in sentences if sentences[look] > phrases[look]}
        """正文的样子: 最常见的, 和多半写成整句的"""
        found = dict.fromkeys(self.rank(p[0]) for p in paragraphs if self.is_heading(p))
        self.levels = {rank: min(level, 6) for level, rank in enumerate(sorted(found, key=lambda rank: -rank[0]), 1)}

    def rank(self, line: Line) -> tuple:
        look = _look(line)
        return look if look[0] <= self.size else look[:1]

    def is_heading(self, paragraph: list[Line]) -> bool:
        look = _look(paragraph[0])
        return (
            look not in self.body
            and look[0] >= self.size
            and all(line.is_uniform and not line.is_alone and _look(line) == look for line in paragraph)
            and _is_phrase(paragraph)
            and self.layouts[paragraph[0].page, look[0]].offset(paragraph[0]) < 3 * look[0]  # 靠右的是落款
        )

    def mark(self, paragraph: list[Line]) -> str:
        return "#" * self.levels[self.rank(paragraph[0])] + " " if self.is_heading(paragraph) else ""


def _is_phrase(paragraph: list[Line]) -> bool:
    """有字, 不是目录的一行, 也不是整句"""

    text = paragraph[-1].text
    return re.search(r"\w", text) is not None and "....." not in text and text[-1] not in "。；，：、.;,:"


def _look(line: Line) -> Look:
    kind = re.search("Hei|黑|Kai|楷", line.style.font)
    return line.style.size, line.style.bold, kind[0] if kind else ""
