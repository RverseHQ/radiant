from collections import defaultdict
from itertools import pairwise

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

    def __init__(self, lines: list[Line], weights: list[float], width: float) -> None:
        cell = lines[0].cell
        if cell:
            gaps = [gap for line in lines for gap in (line.left - cell.left, cell.right - line.right) if gap > 0]
            padding = min([CELL_PADDING, *gaps])
            self.left, self.right = cell.left + padding, cell.right - padding
        else:
            # 行尾的标点可以压扁, 也可以伸到边界外面, 看不出边界在哪里
            ends = [
                (line.right, line.width**2 * weight) for line, weight in zip(lines, weights) if line.text[-1] not in CLOSING
            ]
            self.left = min(line.left for line in lines)
            self.right = _usual([*ends, (width - self.left, width**2)])  # 没几行字时, 就当左右两边留得一样多
        starts, distances = [], {}
        for (line, below), weight in zip(pairwise(lines), weights):
            distance = line.middle - below.middle
            if not self.fits(line, below) and 0 < distance < 3 * line.style.size:  # 写满了才换行的
                starts.append((below.left, weight))
                distances.setdefault(line.style.size, []).append((distance, weight))
        if not cell and starts:
            self.left = _usual(starts)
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

    def __getitem__(self, line: Line) -> Layout:
        """一行字所在的版式"""

        key = line.cell or line.page
        if key not in self.found:
            self.found[key] = self.read(line)
        return self.found[key]

    def read(self, line: Line) -> Layout:
        """同一格里的行, 不在格里就是附近同样宽的页的正文, 越近越算数"""

        width = self.widths[line.page - 1]
        if line.cell:
            lines = [other for other in self.pages[line.page - 1] if other.cell is line.cell] or [line]
            return Layout(lines, [1] * len(lines), width)
        nearby = [
            (other, 1 / (1 + abs(other.page - line.page)))
            for page in self.pages[max(line.page - 1 - REACH, 0) : line.page + REACH]
            for other in page
            if not other.cell and self.widths[other.page - 1] == width
        ]
        lines, weights = zip(*nearby or [(line, 1)])
        return Layout(list(lines), list(weights), width)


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
    return max((value for value, _ in weighted if abs(value - best) < EVEN), default=0)
