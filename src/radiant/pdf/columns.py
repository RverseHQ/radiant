from dataclasses import dataclass
from itertools import pairwise

from radiant.pdf.page import Box, Character

GUTTER = 1
"""两栏之间至少空这么多个字, 比词间的空格宽得多"""

OVERHANG = 0.5
"""行尾的标点可以伸进栏间这么多个字"""

ROWS = 4
"""每一栏至少有这么多行写满了才换的"""

LENGTH = 8
"""写满的行至少这么多个字, 再窄就是表格"""

type Row = list[Character]
"""同一行的字, 从左到右"""

type Gap = tuple[float, float]
"""左右之间的空白"""


@dataclass(slots=True, eq=False)
class Area(Box):
    """分栏的一栏"""

    place: tuple[float, ...]
    """读的次序: 这一排栏的上边, 栏的左边. 栏里套着栏就接着往后写"""


def read_columns(rows: list[Row], place: tuple[float, ...] = ()) -> list[Area]:
    """并排的各栏, 套在里面的排在前面"""

    columns: list[Area] = []
    start = 0
    for i, row in enumerate(rows):
        for gap in _gaps(row, GUTTER) if i >= start else []:
            below, gutter = _follow(rows[i:], gap)
            above, _ = _follow(rows[start : i + 1][::-1], gutter)
            found = _split(rows[i + 1 - above : i + below], place)
            if found:
                columns += found
                start = i + below
                break
    return columns


def _split(band: list[Row], place: tuple[float, ...]) -> list[Area]:
    """从贯穿上下的空白切开几行字. 每一栏都有几行写满了才换的, 至少一栏大半是这样, 不然就是表格或并排的落款"""

    parts = _cut(band)
    full = [_full(part) for part in parts]
    if len(parts) == 1 or not any(sum(f) * 2 > sum(map(_width, part)) for f, part in zip(full, parts)):
        return []

    top, bottom = band[0][0].top, band[-1][0].bottom
    columns: list[Area] = []
    for part, lengths in zip(parts, full):
        box = Area(min(row[0].left for row in part), bottom, max(row[-1].right for row in part), top, ())
        box.place = (*place, -top, box.left)
        inner = read_columns(part, box.place)
        if not inner and len(lengths) < ROWS:
            return []
        columns += [*inner, box]
    return columns


def _follow(rows: list[Row], gap: Gap) -> tuple[int, Gap]:
    """第一行里的空白贯穿几行, 剩下多宽"""

    for count, (last, row) in enumerate(pairwise(rows), 1):
        size = row[0].style.size
        spaces = [(float("-inf"), row[0].left), *_gaps(row, OVERHANG), (row[-1].right, float("inf"))]
        shared = max(((max(gap[0], a), min(gap[1], b)) for a, b in spaces), key=lambda space: space[1] - space[0])
        if shared[1] - shared[0] < OVERHANG * size or abs(last[0].middle - row[0].middle) > 3 * size:
            return count, gap
        gap = shared
    return len(rows), gap


def _cut(rows: list[Row]) -> list[list[Row]]:
    """从每一行都空着的地方切开"""

    characters = sorted((c for row in rows for c in row), key=lambda c: c.left)
    edges, right = [], characters[0].right
    for c in characters:
        if c.left - right > OVERHANG * c.style.size:
            edges.append(c.left)
        right = max(right, c.right)
    bounds = pairwise([float("-inf"), *edges, float("inf")])
    parts = [[[c for c in row if left <= c.left < end] for row in rows] for left, end in bounds]
    return [[row for row in part if row] for part in parts]


def _full(rows: list[Row]) -> list[float]:
    """写满了才换的行各多长: 话没说完, 中间不空, 也不太短"""

    edge = max(row[-1].right for row in rows)
    return [
        _width(row)
        for row in rows
        if row[-1].right > edge - 2 * row[-1].style.size
        and (row[-1].text[-1].isalpha() or row[-1].text[-1] in "，、；,;-")
        and _width(row) > LENGTH * row[0].style.size
        and not _gaps(row, 2)
    ]


def _width(row: Row) -> float:
    return row[-1].right - row[0].left


def _gaps(row: Row, size: float) -> list[Gap]:
    """一行里空了这么多个字以上的地方"""

    return [(a.right, b.left) for a, b in pairwise(row) if b.left - a.right > size * b.style.size]
