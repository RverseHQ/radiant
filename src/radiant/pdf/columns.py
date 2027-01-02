import math
from dataclasses import dataclass
from itertools import pairwise

from radiant.pdf.glyphs import is_wide
from radiant.pdf.page import Box, Character

GUTTER = 1
"""两栏之间至少空这么多个字, 比词间的空格宽得多"""

OVERHANG = 0.5
"""行尾的标点可以伸进栏间这么多个字"""

ROWS = 3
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

    if len(rows) < ROWS:
        return []

    columns: list[Area] = []
    start = 0
    spaces = [[(-math.inf, row[0].left), *_gaps(row, OVERHANG), (row[-1].right, math.inf)] for row in rows]
    tried: set[tuple[int, int]] = set()
    """表格里每一行的每个空白都会碰到同样的几行"""
    for i, row in enumerate(rows):
        for gap in _openings(row, rows[min(i + 1, len(rows) - 1)]) if i >= start else []:
            down, gutter = _follow(rows[i:], spaces[i:], gap)
            up, _ = _follow(rows[start : i + 1][::-1], spaces[start : i + 1][::-1], gutter)
            band = i + 1 - up, i + down
            if band in tried or band[1] - band[0] < ROWS:
                continue
            tried.add(band)
            found = _split(rows[slice(*band)], place)
            if found:
                columns += found
                start = i + down
                break
    return columns


def _openings(row: Row, below: Row) -> list[Gap]:
    """栏间可能在哪里: 一行当中的空白. 左右两栏高低错开时一行里只有一栏的字, 就看上下两行之间"""

    return [gap for pair in (row, [row[-1], below[0]], [below[-1], row[0]]) for gap in _gaps(pair, GUTTER)]


def _split(band: list[Row], place: tuple[float, ...]) -> list[Area]:
    """从贯穿上下的空白切开几行字. 每一栏都有几行写满了才换的, 或者各写各的, 不然就是表格或并排的落款"""

    parts = _cut(band)
    if len(parts) == 1:
        return []

    columns: list[Area] = []
    is_apart = _is_apart(parts)
    for part in parts:
        box = _around(part, band, place)
        inner = read_columns(part, box.place)
        if not inner and not is_apart and not _full(part):
            return []
        columns += [*inner, box]
    return columns


def _is_apart(parts: list[list[Row]]) -> bool:
    """并排的几块各写各的, 行和行高低对不上. 表格和并排的落款, 左右是一行一行对齐的"""

    for left, right in pairwise(parts):
        top, bottom = min(left[0][0].middle, right[0][0].middle), max(left[-1][0].middle, right[-1][0].middle)
        some, others = ([row[0].middle for row in part if bottom <= row[0].middle <= top] for part in (left, right))
        level = sum(any(abs(a - b) < 1 for b in others) for a in some)
        if min(len(some), len(others)) < ROWS or level * 3 > min(len(some), len(others)):
            return False
    return True


def _around(rows: list[Row], band: list[Row], place: tuple[float, ...]) -> Area:
    """一栏占的地方, 并排的几栏上下一样高"""

    top, left = band[0][0].top, min(row[0].left for row in rows)
    return Area(left, band[-1][0].bottom, max(row[-1].right for row in rows), top, (*place, -top, left))


def _follow(rows: list[Row], spaces: list[list[Gap]], gap: Gap) -> tuple[int, Gap]:
    """第一行里的空白贯穿几行, 剩下多宽"""

    for count, (last, row) in enumerate(pairwise(rows), 1):
        shared = max(((max(gap[0], a), min(gap[1], b)) for a, b in spaces[count]), key=lambda space: space[1] - space[0])
        if shared[1] - shared[0] < OVERHANG * row[0].style.size or not _is_close(last, row):
            return count, gap
        gap = shared
    return len(rows), gap


def _cut(rows: list[Row]) -> list[list[Row]]:
    """从每一行都空着的地方切开"""

    edges, right = [-math.inf], math.inf
    for c in sorted((c for row in rows for c in row), key=lambda c: c.left):
        if c.left - right > OVERHANG * c.style.size:
            edges.append(c.left)
        right = max(right, c.right) if right < math.inf else c.right
    parts = [[[c for c in row if left <= c.left < end] for row in rows] for left, end in pairwise([*edges, math.inf])]
    return [[row for row in part if row] for part in parts]


def _full(rows: list[Row]) -> list[float]:
    """写满了才换的行各多长: 话没说完, 中间不空, 也不太短. 只有几行就不算"""

    edge = max(row[-1].right for row in rows)
    full = [
        _width(row)
        for row in rows
        if row[-1].right > edge - (2 if is_wide(row[-1].text[-1]) else 4) * row[-1].style.size
        and stops_midway(row[-1].text)
        and _width(row) > LENGTH * row[0].style.size
        and not _gaps(row, 2)
    ]
    return full if len(full) >= ROWS else []


def stops_midway(text: str) -> bool:
    """话停在半中间, 结尾是字或者逗号"""

    return text[-1].isalpha() or text[-1] in "，、；,;-"


def _is_close(last: Row, row: Row) -> bool:
    """上下挨着"""

    return abs(last[0].middle - row[0].middle) < 3 * row[0].style.size


def _width(row: Row) -> float:
    return row[-1].right - row[0].left


def _gaps(row: Row, size: float) -> list[Gap]:
    """一行里空了这么多个字以上的地方"""

    return [(a.right, b.left) for a, b in pairwise(row) if b.left - a.right > size * b.style.size]
