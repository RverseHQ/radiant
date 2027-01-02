import re
from collections import Counter
from itertools import groupby, pairwise

from radiant.pdf.layout import Layouts
from radiant.pdf.lines import LABEL, Line, is_wide
from radiant.pdf.tables import Table

type Look = tuple[float, bool, str]
"""字号、粗细、黑体楷体还是小标宋, 雅黑多半是缺字体时顶替别的字体的, 不算黑体"""

UNTITLED = re.compile(r"[•●⚫◆▪➢❖·].*|(?!附|第)\w{1,12}[:：].*|.*[。；，：、.;,:]|.*。.*|[\W\d年月日]*")
"""不是标题的话: 列出的一项, “编号：”这样要填的项, 没说完的话, 句子, 日期"""

LISTED = 4
"""同样子的连着这么多个, 中间什么都没有, 是清单或联系方式. 标题后面该有内容"""


class Headings:
    """比正文大、比正文粗、或者换成了黑体、楷体、小标宋的一段是标题。字大的套着字小的, 一样大的, 先出现的样子套着后出现的"""

    def __init__(self, blocks: list[list[Line] | Table], layouts: Layouts) -> None:
        self.layouts = layouts
        sentences = [
            line for b in blocks if not isinstance(b, Table) and b[-1].text[-1] == "。" for line in b if _is_text(line)
        ]
        looks: Counter[Look] = Counter()
        for line in sentences or [line for b in blocks for line in (b.lines if isinstance(b, Table) else b)]:
            looks[_look(line)] += len(line.text)

        self.body = max(looks, key=lambda look: looks[look], default=(0.0, False, ""))
        """正文的样子: 写成句子的里面最常见的, 一句都没有的就是标题和表格, 看表格里的字"""

        runs = [(rank, [b for b in run if not isinstance(b, Table)]) for rank, run in groupby(blocks, self.rank)]
        runs = [(rank, run) for rank, run in runs if rank and len(run) < LISTED]
        order = sorted(dict.fromkeys(rank for rank, _ in runs), key=lambda rank: -rank[0][0])  # 一样大的, 先出现的在前
        self.levels: dict[int, int] = {}
        """各个标题是几级"""
        above: list[int] = []
        for rank, run in runs:
            above = [*(level for level in above if level < order.index(rank)), order.index(rank)]
            self.levels |= dict.fromkeys(map(id, run), len(above))
            for lower, upper in pairwise(run[::-1]):
                if self.is_same_title(upper, lower):
                    upper += lower
                    lower.clear()

    def is_same_title(self, upper: list[Line], lower: list[Line]) -> bool:
        """样子相同的两段是一个标题排成几行: 都居中, 紧挨着, 没有编号. 西文的接起来会少空格, 不接"""

        last, line = upper[-1], lower[0]
        sides = [(other.left - self.layouts[other].left, self.layouts[other].right - other.right) for other in [*upper, *lower]]
        return (
            all(abs(before - after) < line.style.size for before, after in sides)
            and 0 < last.middle - line.middle < 2.5 * line.style.size
            and not _numbering(upper[0]) + _numbering(line)
            and is_wide(last.text[-1]) + is_wide(line.text[0]) > 0
        )

    def mark(self, paragraph: list[Line]) -> str:
        """标题前面的 #, 不是标题就没有"""

        level = self.levels.get(id(paragraph), 0)
        return "#" * min(level, 6) + " " * (level > 0)

    def rank(self, block: list[Line] | Table) -> tuple:
        """决定谁套着谁的样子, 比正文大的不看粗细和字体. 不是标题就是空的"""

        if isinstance(block, Table) or not self.is_heading(block):
            return ()
        look = _look(block[0])
        return look[:1] if look[0] > self.body[0] else look, _numbering(block[0])

    def is_heading(self, paragraph: list[Line]) -> bool:
        first = paragraph[0]
        look = size, bold, kind = _look(first)
        body_size, body_bold, body_kind = self.body
        layout = self.layouts[first]
        return (
            (size > body_size or size == body_size and (bold > body_bold or kind not in ("", body_kind)))
            and all(_is_text(line) and _look(line) == look for line in paragraph)
            and not UNTITLED.fullmatch("".join(line.text for line in paragraph))
            and first.left - layout.left < layout.right - first.right + 3 * size  # 靠右的是落款
        )


def _is_text(line: Line) -> bool:
    """不是图片、表格和目录"""

    return not line.is_alone and not line.cell and not line.is_contents


def _look(line: Line) -> Look:
    kind = re.search("YaHei|雅黑|Hei|黑|Kai|楷|XBS|小标宋", line.style.font)
    return line.style.size, line.style.bold, kind[0] if kind else ""


def _numbering(line: Line) -> str:
    """编号的样子, 比如“第三章”和“第十章”都是“第一章”, 没有编号就是空的"""

    label = LABEL.match(line.text)
    return re.sub(r"\d+", "1", re.sub("[一二三四五六七八九十百]+", "一", label[0])) if label else ""
