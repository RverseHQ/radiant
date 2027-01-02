import re
from collections import Counter

from radiant.pdf.layout import Layouts
from radiant.pdf.lines import LABEL, Line
from radiant.pdf.tables import Table

type Look = tuple[float, bool, str]
"""字号、粗细、黑体楷体还是小标宋, 雅黑多半是缺字体时顶替别的字体的, 不算黑体"""

UNTITLED = re.compile(r"[•●⚫◆▪➢❖·].*|(?!附|第)\w{1,12}[:：].*|.*[。；，：、.;,:]|.*。.*|[\W\d年月日]*")
"""不是标题的话: 列出的一项, “编号：”这样要填的项, 没说完的话, 句子, 日期"""


class Headings:
    """比正文大、比正文粗、或者换成了黑体、楷体、小标宋的一段是标题。字大的套着字小的, 一样大的, 先出现的样子套着后出现的"""

    def __init__(self, blocks: list[list[Line] | Table], layouts: Layouts) -> None:
        self.layouts = layouts
        paragraphs = [block for block in blocks if not isinstance(block, Table)]
        sentences = [line for p in paragraphs if p[-1].text[-1] == "。" for line in p if _is_text(line)]
        looks: Counter[Look] = Counter()
        for line in sentences or [line for block in blocks for line in (block.lines if isinstance(block, Table) else block)]:
            looks[_look(line)] += len(line.text)

        self.body = max(looks, key=lambda look: looks[look], default=(0.0, False, ""))
        """正文的样子: 写成句子的里面最常见的, 一句都没有的就是标题和表格, 看表格里的字"""
        found = dict.fromkeys(self.rank(p[0]) for p in paragraphs if self.is_heading(p))
        self.order = {rank: i for i, rank in enumerate(sorted(found, key=lambda rank: -rank[0][0]))}
        """各种样子的标题从高到低的次序"""
        self.above: list[int] = []
        """套着当前位置的各层标题, 从外到里"""

    def rank(self, line: Line) -> tuple:
        """决定谁套着谁的样子, 比正文大的不看粗细和字体"""

        look = _look(line)
        return look[:1] if look[0] > self.body[0] else look, _numbering(line)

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

    def mark(self, paragraph: list[Line]) -> str:
        """标题前面的 #, 不是标题就没有。套在几层里面要看前面的标题, 所以按顺序读"""

        if not self.is_heading(paragraph):
            return ""

        order = self.order[self.rank(paragraph[0])]
        self.above = [*(above for above in self.above if above < order), order]
        return "#" * min(len(self.above), 6) + " "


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
