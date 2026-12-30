from itertools import pairwise

from radiant.grid import Cell
from radiant.lines import Line

type Column = tuple[int, int] | None
"""表格里的一栏, 用左右边框表示, 不在表格里是 None"""

SENTENCE_END = "。！？"
"""一句话的结尾"""

EVEN = 2
"""位置差这么多以内算对齐"""

CELL_PADDING = 6
"""格里的字离边框多远, Word 默认是 5.4"""


class Layout:
    """几行字的版式"""

    def __init__(self, lines: list[Line]) -> None:
        self.right = _usual([(line.right, line.width) for line in lines])
        """写满的行到哪里"""
        cell = lines[0].cell if lines else None
        if cell:
            self.right = max(self.right, cell.right - CELL_PADDING)

        wrapped = [(a, b) for a, b in pairwise(lines) if a.right > self.right - EVEN and _is_unfinished(a, b)]
        starts = [b.left for _, b in wrapped]
        # 格里的字常常居中, 写满的行最靠左
        self.left = (
            min(starts)
            if cell and starts
            else _usual([(x, 1) for x in starts]) or min((line.left for line in lines), default=0)
        )
        """换行后从哪里开始"""
        self.pitch = _usual([(a.middle - b.middle, 1) for a, b in wrapped]) or 2 * _size(lines)
        """换行后离上一行多远"""
        ends = [line.right for line in lines if line.right > self.right - EVEN]
        self.is_clear = len(wrapped) > 0 and len(ends) > 1 and max(ends) < self.right + 2 * _size(lines)
        """看得出哪里算写满: 至少有两行在同一个地方结束, 也没有行超出去很多"""

    def offset(self, line: Line) -> float:
        """偏离正中多少, 靠右是正的"""

        return (line.left - self.left) - (self.right - line.right)


class Layouts:
    """各处的版式"""

    def __init__(self, pages: list[list[Line]]) -> None:
        self.pages = [[line for line in page if not line.is_alone] for page in pages]
        self.found: dict[tuple[int, Cell | None, float], Layout] = {}

    def __getitem__(self, line: Line) -> Layout:
        """一行字所在的版式"""

        key = line.page, line.cell, line.style.size
        if key not in self.found:
            self.found[key] = self.read(line)
        return self.found[key]

    def read(self, line: Line) -> Layout:
        """先看同一格里同样大的字, 看不出来就看整格, 再看前后页的同一栏"""

        nearby = [other for page in self.pages[max(line.page - 2, 0) : line.page + 1] for other in page]
        cell = [other for other in nearby if other.page == line.page and other.cell == line.cell]
        for lines in ([other for other in cell if other.style.size == line.style.size], cell):
            layout = Layout(lines)
            if layout.is_clear:
                return layout
        return Layout([other for other in nearby if column(other) == column(line)])


def column(line: Line) -> Column:
    """一行字所在的栏"""

    return (round(line.cell.left), round(line.cell.right)) if line.cell else None


def _is_unfinished(line: Line, below: Line) -> bool:
    """话没说完, 紧挨着还有一行"""

    return line.text[-1] not in SENTENCE_END and 0 < line.middle - below.middle < 3 * line.style.size


def _size(lines: list[Line]) -> float:
    """第一行的字号, 同一处的字差不多大"""

    return lines[0].style.size if lines else 0


def _usual(weighted: list[tuple[float, float]]) -> float:
    """占比重最大的数, 差不多大的算同一个"""

    totals = {value: sum(w for v, w in weighted if abs(v - value) < EVEN) for value, _ in weighted}
    return max(totals, key=lambda value: (totals[value], value), default=0)
