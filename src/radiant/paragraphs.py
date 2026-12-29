from itertools import pairwise

from radiant.cells import Cell
from radiant.lines import Line

SENTENCE_END = "。；："
"""一句话的结尾, 写满的行正好在这里结束时, 下一行多半是另一段"""

EVEN = 2
"""位置差这么多以内算对齐"""

CELL_PADDING = 6
"""格里的字离边框多远, Word 默认是 5.4"""

TIGHT = 1.7
"""标题排成几行时, 行距不到字号的这么多倍。封面上各写各的几行离得更远"""


class Layout:
    """几行字的版式"""

    def __init__(self, lines: list[Line]) -> None:
        self.lines = lines
        edges = [(line.right, line.width) for line in lines]
        self.right = _usual(edges)
        if lines and lines[0].cell:
            self.right = max(self.right, lines[0].cell.right - CELL_PADDING)
        """写满的行到哪里"""

        wrapped = [(a, b) for a, b in pairwise(lines) if a.right > self.right - EVEN and a.text[-1] not in SENTENCE_END]
        self.left = _usual([(b.left, 1) for _, b in wrapped])
        """写满以后另起的行从哪里开始"""
        self.pitch = _usual([(a.middle - b.middle, 1) for a, b in wrapped if a.page == b.page])
        """写满以后另起的行离上一行多远"""
        self.is_clear = bool(wrapped) and sum(abs(right - self.right) < EVEN for right, _ in edges) > 1
        """看得出哪里算写满, 至少要有两行在同一个地方结束"""

    def offset(self, line: Line) -> float:
        """偏离正中多少, 靠右是正的"""

        return (line.left - self.left) - (self.right - line.right)

    def is_centered(self, line: Line) -> bool:
        """左右空得一样多, 又不和别的行左边对齐"""

        aligned = [other for other in self.lines if abs(other.left - line.left) < EVEN]
        return abs(self.offset(line)) < line.style.size and line.left - self.left > line.style.size / 2 and len(aligned) < 2


class Layouts:
    """每一行所在的版式"""

    def __init__(self, pages: list[list[Line]]) -> None:
        self.pages = [[line for line in page if not line.is_alone] for page in pages]
        self.found: dict[tuple[int, Cell | None, float], Layout] = {}

    def __getitem__(self, line: Line) -> Layout:
        """先看同一页同一格里同样大的字, 看不出来就看整格, 再看前后页的同一栏"""

        key = line.page, line.cell, line.style.size
        if key not in self.found:
            page = [other for other in self.pages[line.page - 1] if other.cell == line.cell]
            layout = Layout([other for other in page if other.style.size == line.style.size])
            if not layout.is_clear:
                layout = Layout(page)
            if not layout.is_clear:
                nearby = [other for page in self.pages[max(line.page - 2, 0) : line.page + 1] for other in page]
                column = line.cell and line.cell[:2]
                layout = Layout([other for other in nearby if (other.cell and other.cell[:2]) == column])
            self.found[key] = layout
        return self.found[key]


def _usual(weighted: list[tuple[float, float]]) -> float:
    """占比重最大的数, 差不多大的算同一个"""

    totals = {value: sum(w for v, w in weighted if abs(v - value) < EVEN) for value, _ in weighted}
    return max(totals, key=lambda value: (totals[value], value), default=0)


def join(lines: list[Line], layouts: Layouts) -> list[list[Line]]:
    """把被排版断开的行接回成一段"""

    paragraphs: list[list[Line]] = []
    latest: dict[tuple[int, int] | None, list[Line]] = {}
    """每一栏里最近的一段"""
    for line in lines:
        column = line.cell and line.cell[:2]
        paragraph = latest.get(column)
        if paragraph and not line.is_alone and _continues(paragraph, line, layouts[paragraph[-1]]):
            paragraph.append(line)
        else:
            paragraphs.append([line])
            if not line.is_alone:
                latest[column] = paragraphs[-1]
    return paragraphs


def _continues(paragraph: list[Line], line: Line, layout: Layout) -> bool:
    """这一行是不是接着上一段"""

    last = paragraph[-1]
    size = last.style.size
    if last.page == line.page and last.cell != line.cell or abs(size - line.style.size) > 1 or "....." in last.text:
        return False

    distance = last.middle - line.middle if last.page == line.page else 0
    is_labeled = line.hanging > line.left
    room = layout.right - last.right
    if layout.is_centered(last) and abs(layout.offset(line)) < size:
        room *= 2  # 居中的行两边都有地方
    if layout.is_centered(line) and last.style == line.style and not is_labeled:
        return room < line.first_word - 1 or layout.is_centered(last) and distance < size * TIGHT

    def starts_at(x: float) -> bool:
        return abs(line.left - x) < size / 2

    # 首行缩进和悬挂缩进的段落, 话没说完时, 第二行的位置就说明它是接着的, 不必正好写满
    is_wrapped = starts_at(layout.left) and paragraph[0].left > line.left + size / 2
    is_hanging = starts_at(paragraph[0].hanging) and paragraph[0].hanging > paragraph[0].left
    slack = size * 2 if (is_wrapped or is_hanging) and last.text[-1] not in SENTENCE_END else -1
    if room > line.first_word + slack or distance > max(layout.pitch, size) * 1.2 or is_labeled and not is_wrapped:
        return False
    if len(paragraph) > 1:
        return starts_at(last.left)
    return is_hanging or starts_at(layout.left) or line.left < last.left - size / 2
