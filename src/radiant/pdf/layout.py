from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from itertools import chain, pairwise

from radiant.pdf.areas import LENGTH, ROWS, Area, stops_midway
from radiant.pdf.glyphs import is_wide
from radiant.pdf.lines import Line
from radiant.pdf.rows import CLOSING, FAR

EVEN = 2
"""位置差这么多以内算对齐"""

INDENT = 6
"""缩进不会超过这么多个字, 再多就是靠右的落款"""

CELL_PADDING = 5.4
"""格里的字离边框多远, 这是 Word 的默认值"""

REACH = 2
"""签字页和附件的封面写不满几行, 要看前后几页才知道边界在哪里"""

HANGING = 4
"""一块字里首行最多差这么多个字, “抄送：”后面的行也是这样对齐"""


@dataclass(slots=True)
class Layout:
    """一处地方的字写在哪两条边之间"""

    left: float
    right: float

    @property
    def width(self) -> float:
        return self.right - self.left

    def is_centered(self, line: Line, slack: float = EVEN) -> bool:
        return abs(line.left - self.left - (self.right - line.right)) < slack

    def room(self, line: Line) -> float:
        """这一行还剩多宽。居中的行两边都是剩下的, 靠右的行剩在左边"""

        before, after = line.left - self.left, self.right - line.right
        if self.is_centered(line):
            return before + after
        return before if before > INDENT * line.style.size else after

    def fits(self, line: Line, below: Line) -> bool:
        """下一行的第一个词这一行也放得下, 换行就不是因为写满了"""

        is_solid = is_wide(line.text[-1]) and is_wide(below.text[0])  # 不然有空格, 汉字和西文之间也自动空四分之一个字
        return self.room(line) >= below.first_word + (0 if is_solid else line.style.size / 4)


class Layouts:
    """各行字所在的版式"""

    def __init__(self, pages: list[list[Line]], widths: Sequence[float]) -> None:
        self.pages = [[line for line in page if not line.is_alone and (line.area or not line.cell)] for page in pages]
        """不算写在格里的, 格的边界是画出来的"""
        self.widths = widths
        """各页的纸多宽"""
        self.found: dict[Area | int | Line, Layout] = {}
        """一栏的, 第几页的, 和页上窄的一块里各行的"""

    def __getitem__(self, line: Line) -> Layout:
        if line.area:
            if line.area not in self.found:
                self.found[line.area] = self.read_area(line.area, line.page)
            return self.found[line.area]
        if line.cell:
            return Layout(line.cell.left + CELL_PADDING, line.cell.right - CELL_PADDING)
        if line.page not in self.found:
            self.found[line.page] = self.read_page(line)
            self.add_narrow(line.page)
        return self.found.get(line) or self.found[line.page]

    def read_area(self, area: Area, page: int) -> Layout:
        lines = [line for line in self.pages[page - 1] if line.area is area]
        return Layout(area.left, right_edge(lines, page, area.right, area.width))

    def read_page(self, line: Line) -> Layout:
        """不到一页的字看不出边界, 就看前后页同样宽的, 越近越算数。再没有, 就当左右两边留得一样多"""

        width = self.widths[line.page - 1]
        near = chain(*self.pages[max(line.page - 1 - REACH, 0) : line.page + REACH])
        lines = [other for other in near if not other.area and self.widths[other.page - 1] == width] or [line]
        left = sorted(other.left for other in lines)[len(lines) // 20]  # 偶尔有几行字伸到外面
        return Layout(left, right_edge(lines, line.page, width - left, width))

    def add_narrow(self, page: int) -> None:
        """比一页窄的几块字, 各以自己最长的一行为边界: 抄送的单位, 表格下的说明, 文本框"""

        for block in split_blocks([line for line in self.pages[page - 1] if not line.area]):
            layout = Layout(min(line.left for line in block), max(line.right for line in block))
            if layout.width < self.found[page].width - block[0].style.size and is_wrapped(block, layout):
                self.found |= dict.fromkeys(block, layout)


def split_blocks(lines: list[Line]) -> list[list[Line]]:
    """上下挨着, 左边差不多齐的几行算一块"""

    blocks: list[list[Line]] = []
    for line in lines:
        size = line.style.size
        first, last = (blocks[-1][0], blocks[-1][-1]) if blocks else (line, line)
        if blocks and abs(line.left - first.left) < HANGING * size and abs(last.middle - line.middle) < FAR * size:
            blocks[-1].append(line)
        else:
            blocks.append([line])
    return blocks


def is_wrapped(block: list[Line], layout: Layout) -> bool:
    """有几行话没说完, 又恰好放不下下一个词, 就是排满了才换行的"""

    wrapped = [
        line
        for line, below in pairwise(block)
        if not layout.fits(line, below) and stops_midway(line.text) and line.width > LENGTH * line.style.size
    ]
    hanging = block[0].is_labeled and all(abs(line.left - block[0].hanging) < line.style.size / 2 for line in block[1:])
    return len(wrapped) >= ROWS - hanging  # 悬挂着的已经看得出是一块


def right_edge(lines: list[Line], page: int, default: float, width: float) -> float:
    """写满的行到哪里: 占分量最多的地方。越长的行越可能写满, 行尾的标点可以压扁也可以伸出去, 看不出来"""

    close = sorted(line.right for line in lines if 0 < default - line.right < 2 * line.style.size)
    ends = [(close[-1] if len(close) > 1 else default, width**2)]  # 没几行字时, 默认的边界也算一行写满的
    for line in lines:
        if line.text[-1] not in CLOSING:
            ends.append((line.right, line.width**2 / (1 + abs(line.page - page))))

    totals: Counter[int] = Counter()
    for end, weight in ends:
        totals[round(end)] += round(weight)
    best = max(totals, key=lambda end: totals[end - 1] + totals[end] + totals[end + 1])
    near = [(end, weight) for end, weight in ends if abs(end - best) < EVEN]
    return sum(end * weight for end, weight in near) / sum(weight for _, weight in near)
