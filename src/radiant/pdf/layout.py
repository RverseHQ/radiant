from collections import Counter
from dataclasses import dataclass
from itertools import chain

from radiant.pdf.glyphs import is_wide
from radiant.pdf.lines import Line
from radiant.pdf.rows import CLOSING

EVEN = 2
"""位置差这么多以内算对齐"""

INDENT = 6
"""缩进不会超过这么多个字, 再多就是靠右的落款"""

CELL_PADDING = 5.4
"""格里的字离边框多远, 这是 Word 的默认值"""

REACH = 2
"""签字页和附件的封面写不满几行, 要看前后几页才知道边界在哪里"""


@dataclass(slots=True)
class Layout:
    """一处地方的字写在哪两条边之间"""

    left: float
    right: float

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


class Layouts:
    """各处的版式"""

    def __init__(self, pages: list[list[Line]], widths: list[float]) -> None:
        self.widths = widths
        """各页的纸多宽"""
        self.pages = [[line for line in page if not line.is_alone] for page in pages]
        self.found: dict[object, Layout] = {}

    def __getitem__(self, line: Line) -> Layout:
        """一行字所在的版式"""

        key = line.area or line.cell or line.page
        if key not in self.found:
            self.found[key] = self.read(line)
        return self.found[key]

    def read(self, line: Line) -> Layout:
        """格的边界是画出来的, 栏和整页的要从字看出来"""

        if line.area:
            lines = [other for other in self.pages[line.page - 1] if other.area is line.area]
            return Layout(line.area.left, _right(lines, line.page, line.area.right, line.area.width))
        if line.cell:
            return Layout(line.cell.left + CELL_PADDING, line.cell.right - CELL_PADDING)

        # 不到一页的字看不出边界, 就看前后页同样宽的, 越近越算数. 再没有, 就当左右两边留得一样多
        width = self.widths[line.page - 1]
        pages = self.pages[max(line.page - 1 - REACH, 0) : line.page + REACH]
        lines = [
            other for other in chain(*pages) if not other.cell and not other.area and self.widths[other.page - 1] == width
        ] or [line]
        left = sorted(other.left for other in lines)[len(lines) // 20]  # 偶尔有几行字伸到外面
        return Layout(left, _right(lines, line.page, width - left, width))


def _right(lines: list[Line], page: int, default: float, width: float) -> float:
    """写满的行到哪里: 占分量最多的地方. 越长的行越可能写满, 行尾的标点可以压扁也可以伸出去, 看不出来"""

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
