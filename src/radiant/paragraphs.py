from itertools import pairwise

from radiant.lines import CLOSING, Line

SENTENCE_END = "。；："
"""一句话的结尾, 写满的行正好在这里结束时多半是一段完了"""

EVEN = 2
"""位置差这么多以内算对齐"""

TIGHT = 1.7
"""标题排成几行时, 行距不到字号的这么多倍。封面上各写各的几行离得更远"""


class Layout:
    """几行字的版式"""

    def __init__(self, lines: list[Line]) -> None:
        edges = [(line.right, line.width) for line in lines if line.text[-1] not in CLOSING]
        self.right = _usual(edges)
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


def _usual(weighted: list[tuple[float, float]]) -> float:
    """占比重最大的数, 差不多大的算同一个"""

    totals = {value: sum(w for v, w in weighted if abs(v - value) < EVEN) for value, _ in weighted}
    return max(totals, key=lambda value: (totals[value], value), default=0)


def read_layouts(pages: list[list[Line]]) -> dict[tuple[int, float], Layout]:
    """每页每种字号的版式: 先看同页同字号的行, 看不出来就看整页, 再看前后页"""

    pages = [[line for line in page if not line.is_alone] for page in pages]
    layouts = {}
    for i, page in enumerate(pages):
        whole = Layout(page)
        if not whole.is_clear:
            whole = Layout([line for nearby in pages[max(i - 1, 0) : i + 2] for line in nearby])
        for size in {line.style.size for line in page}:
            same = Layout([line for line in page if line.style.size == size])
            layouts[i + 1, size] = same if same.is_clear else whole
    return layouts


def join(lines: list[Line], layouts: dict[tuple[int, float], Layout]) -> list[list[Line]]:
    """把被排版断开的行接回成一段"""

    paragraphs: list[list[Line]] = []
    for line in lines:
        last = paragraphs[-1][-1] if paragraphs else None
        if last and not last.is_alone and _continues(paragraphs[-1], line, layouts[last.page, last.style.size]):
            paragraphs[-1].append(line)
        else:
            paragraphs.append([line])
    return paragraphs


def _continues(paragraph: list[Line], line: Line, layout: Layout) -> bool:
    """这一行是不是接着上一段"""

    last = paragraph[-1]
    size = last.style.size
    if line.is_alone or abs(size - line.style.size) > 1 or "....." in last.text:
        return False

    distance = last.middle - line.middle if last.page == line.page else 0
    is_labeled = line.hanging > line.left
    room = layout.right - last.right
    if _is_centered(last, layout) and abs(layout.offset(line)) < size:
        room *= 2  # 居中的行两边都有地方
    is_full = room < line.first_word - 1

    if _is_centered(line, layout) and (is_full or _is_centered(last, layout)):
        return last.style == line.style and (is_full or distance < size * TIGHT and not is_labeled)
    if not is_full or distance > max(layout.pitch * 1.2, size * 1.2):
        return False
    if len(paragraph) > 1:
        return abs(line.left - last.left) < size / 2
    if line.left < last.left - size / 2:
        return True
    if is_labeled and last.text[-1] in SENTENCE_END:
        return False
    starts = [layout.left, last.hanging] if last.hanging > last.left else [layout.left]
    return any(abs(line.left - start) < size / 2 for start in starts)


def _is_centered(line: Line, layout: Layout) -> bool:
    return abs(layout.offset(line)) < line.style.size < (line.left - layout.left) * 2
