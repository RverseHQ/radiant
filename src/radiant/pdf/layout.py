import math
from collections import defaultdict
from itertools import pairwise

from radiant.pdf.grid import Cell
from radiant.pdf.lines import CLOSING, Line, is_wide

type Column = tuple[int, int] | None
"""表格里的一栏, 用左右边框表示, 不在表格里是 None"""

EVEN = 2
"""位置差这么多以内算对齐"""

INDENT = 6
"""缩进不会超过这么多个字, 再多就是靠右的落款"""

CELL_PADDING = 5.4
"""格里的字离边框多远, 这是 Word 的默认值"""

REACH = 2
"""签字页和附件的封面写不满几行, 要看前后几页才知道边界在哪里"""


class Layout:
    """一处地方的字写在哪两条边之间"""

    def __init__(self, left: float, right: float, lines: list[Line]) -> None:
        self.left, self.right = left, right
        distances: dict[float, list[tuple[float, float]]] = {}
        for line, below in pairwise(lines):
            distance = line.middle - below.middle
            if not self.fits(line, below) and 0 < distance < 4 * line.style.size:  # 写满了才换行的
                distances.setdefault(line.style.size, []).append((distance, 1))
        self.pitches = {size: _usual(found) for size, found in distances.items()}
        """各种大小的字换行后离上一行多远"""

    def pitch(self, size: float) -> float:
        """这么大的字换行后离上一行多远"""

        return self.pitches.get(size, 2 * size)

    def room(self, line: Line, below: Line) -> float:
        """这一行还剩多宽. 居中的行两边都是剩下的, 靠右的行剩在左边"""

        before, after = line.left - self.left, self.right - line.right
        if abs(before - after) < EVEN and abs(line.left - below.left) > EVEN:
            return before + after
        return before if before > INDENT * line.style.size else after

    def fits(self, line: Line, below: Line) -> bool:
        """下一行的第一个词这一行也放得下, 换行就不是因为写满了"""

        is_mixed = is_wide(line.text[-1]) != is_wide(below.text[0])  # 汉字和西文之间自动空四分之一个字
        return self.room(line, below) >= below.first_word + (line.style.size / 4 if is_mixed else 0)

    def offset(self, line: Line) -> float:
        """偏离正中多少, 靠右是正的"""

        return (line.left - self.left) - (self.right - line.right)


class Layouts:
    """各处的版式"""

    def __init__(self, pages: list[list[Line]], widths: list[float]) -> None:
        self.widths = widths
        """各页的纸多宽"""
        self.pages = [[line for line in page if not line.is_alone] for page in pages]
        self.found: dict[object, Layout] = {}
        cells: dict[Cell, float] = {}
        for page in self.pages:
            for line in page:
                if line.cell:
                    cells[line.cell] = min(line.left - line.cell.left, cells.get(line.cell, math.inf))
        usual = _usual([(CELL_PADDING, len(cells) / 2), *((gap, 1) for gap in cells.values() if gap >= 0)])
        self.padding = CELL_PADDING if abs(usual - CELL_PADDING) < EVEN else usual
        """格里的字离边框多远, 一份文件里多半都一样. 居中的格各不相同, 看不出来就用默认值"""

    def __getitem__(self, line: Line) -> Layout:
        """一行字所在的版式"""

        key = line.area or line.cell or line.page
        if key not in self.found:
            self.found[key] = self.read(line)
        return self.found[key]

    def read(self, line: Line) -> Layout:
        """格的边界是画出来的, 栏和整页的要从字看出来"""

        page = [other for other in self.pages[line.page - 1] if other.cell is line.cell and other.area is line.area]
        if line.area:
            return Layout(line.area.left, _right(page, line.area.right, line.area.width), page)
        if line.cell:
            return Layout(line.cell.left + self.padding, line.cell.right - self.padding, page)

        # 不到一页的字看不出边界, 就看前后页同样宽的, 越近越算数. 再没有, 就当左右两边留得一样多
        width = self.widths[line.page - 1]
        nearby = [
            other
            for page in self.pages[max(line.page - 1 - REACH, 0) : line.page + REACH]
            for other in page
            if not other.cell and not other.area and self.widths[other.page - 1] == width
        ]
        left = sorted(other.left for other in nearby or [line])[len(nearby) // 20]  # 偶尔有几行字伸到外面
        return Layout(left, _right(nearby, width - left, width, line.page), nearby)


def column(line: Line) -> Column:
    """一行字所在的栏"""

    return (round(line.cell.left), round(line.cell.right)) if line.cell else None


def _usual(weighted: list[tuple[float, float]]) -> float:
    """占比重最大的数, 差不多大的算同一个"""

    totals: defaultdict[int, float] = defaultdict(float)
    for value, weight in weighted:
        for near in range(round(value) - 1, round(value) + 2):
            totals[near] += weight
    best = max(totals, key=lambda near: totals[near], default=0)
    near = [(value, weight) for value, weight in weighted if abs(value - best) < EVEN]
    return sum(value * weight for value, weight in near) / (sum(weight for _, weight in near) or 1)


def _right(lines: list[Line], default: float, width: float, page: int = 0) -> float:
    """写满的行到哪里. 越长的行越可能写满, 行尾的标点可以压扁也可以伸出去, 看不出来"""

    ends = [
        (line.right, line.width**2 / (1 + abs(line.page - page) if page else 1))
        for line in lines
        if line.text[-1] not in CLOSING
    ]
    close = sorted(line.right for line in lines if 0 < default - line.right < 2 * line.style.size)
    return _usual([*ends, (close[-1] if len(close) > 1 else default, width**2)])
