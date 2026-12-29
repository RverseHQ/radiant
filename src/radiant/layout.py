from itertools import pairwise

from radiant.cells import Cell
from radiant.lines import Line

type Column = tuple[int, int] | None
"""表格里的一栏, 用左右边框表示, 不在表格里是 None"""

SENTENCE_END = "。；：！？"
"""一句话的结尾, 写满的行正好在这里结束时, 下一行多半是另一段"""

EVEN = 2
"""位置差这么多以内算对齐"""

CELL_PADDING = 6
"""格里的字离边框多远, Word 默认是 5.4"""


class Layout:
    """几行字的版式"""

    def __init__(self, lines: list[Line]) -> None:
        self.lines = lines
        edges = [(line.right, line.width) for line in lines]
        self.right = _usual(edges)
        """写满的行到哪里"""
        if lines and lines[0].cell:
            self.right = max(self.right, lines[0].cell.right - CELL_PADDING)

        full = [(a, b) for a, b in pairwise(lines) if a.right > self.right - EVEN and _is_unfinished(a, b)]
        self.left = _usual([(b.left, 1) for _, b in full]) or min((line.left for line in lines), default=0)
        """写满以后另起的行从哪里开始"""
        self.pitch = _usual([(a.middle - b.middle, 1) for a, b in full])
        """写满以后另起的行离上一行多远"""
        ends = [right for right, _ in edges if right > self.right - EVEN]
        self.is_clear = len(full) > 0 and len(ends) > 1 and max(ends) < self.right + 2 * lines[0].style.size
        """看得出哪里算写满: 至少有两行在同一个地方结束, 也没有行超出去很多"""

    def offset(self, line: Line) -> float:
        """偏离正中多少, 靠右是正的"""

        return (line.left - self.left) - (self.right - line.right)

    def is_centered(self, line: Line) -> bool:
        """左右空得一样多, 又不和别的行左边对齐"""

        aligned = [other for other in self.lines if abs(other.left - line.left) < EVEN]
        return abs(self.offset(line)) < line.style.size and line.left - self.left > line.style.size / 2 and len(aligned) < 2


class Layouts:
    """各处的版式"""

    def __init__(self, pages: list[list[Line]]) -> None:
        self.pages = [[line for line in page if not line.is_alone] for page in pages]
        self.found: dict[tuple[int, Cell | None, float], Layout] = {}

    def __getitem__(self, line: Line) -> Layout:
        """一行字所在的版式: 先看同一页同一格里同样大的字, 看不出来就看整格, 再看前后页的同一栏"""

        key = line.page, line.cell, line.style.size
        if key not in self.found:
            page = [other for other in self.pages[line.page - 1] if other.cell == line.cell]
            layout = Layout([other for other in page if other.style.size == line.style.size])
            if not layout.is_clear:
                layout = Layout(page)
            if not layout.is_clear:
                nearby = [other for page in self.pages[max(line.page - 2, 0) : line.page + 1] for other in page]
                layout = Layout([other for other in nearby if column(other) == column(line)])
            self.found[key] = layout
        return self.found[key]


def column(line: Line) -> Column:
    return line.cell and line.cell[:2]


def _is_unfinished(line: Line, below: Line) -> bool:
    """话没说完, 紧挨着还有一行"""

    return line.text[-1] not in SENTENCE_END and 0 < line.middle - below.middle < 3 * line.style.size


def _usual(weighted: list[tuple[float, float]]) -> float:
    """占比重最大的数, 差不多大的算同一个"""

    totals = {value: sum(w for v, w in weighted if abs(v - value) < EVEN) for value, _ in weighted}
    return max(totals, key=lambda value: (totals[value], value), default=0)
