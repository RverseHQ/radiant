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

NARROW = 0.9
"""只有整页的这么宽"""

INDENT = 4
"""首行最多缩进这么多个字, “抄送：”后面的行也是这样对齐"""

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
    spaces = [_spaces(row) for row in rows]
    failed: set[tuple[int, int]] = set()
    """切不开的几行, 表格里每一行的每个空白都会再碰到"""
    for i, row in enumerate(rows):
        for gap in _gaps(row, GUTTER) if i >= start else []:
            below, gutter = _follow(rows[i:], spaces[i:], gap)
            above, _ = _follow(rows[start : i + 1][::-1], spaces[start : i + 1][::-1], gutter)
            band = i + 1 - above, i + below
            if band in failed or band[1] - band[0] < ROWS:
                continue
            failed.add(band)
            found = _split(rows[slice(*band)], place)
            if found:
                columns += found
                start = i + below
                break
    return columns


def read_blocks(rows: list[Row]) -> list[Area]:
    """旁边没有字的一栏, 比整页窄, 换行不看整页的边界: 抄送的单位, 表格下面的说明, 文本框"""

    blocks: list[list[Row]] = []
    for last, row in pairwise([[], *rows]):
        if last and abs(row[0].left - blocks[-1][0][0].left) < INDENT * row[0].style.size and _is_close(last, row):
            blocks[-1].append(row)
        else:
            blocks.append([row])

    width = max((row[-1].right for row in rows), default=0) - min((row[0].left for row in rows), default=0)
    boxes = [_around(block) for block in blocks if _is_article(block, _full(block))]
    return [box for box in boxes if box.width < width * NARROW]


def _split(band: list[Row], place: tuple[float, ...]) -> list[Area]:
    """从贯穿上下的空白切开几行字. 每一栏都有几行写满了才换的, 至少一栏大半是这样, 不然就是表格或并排的落款"""

    parts = _cut(band)
    full = [_full(part) for part in parts]
    is_apart = _is_apart(parts)
    if len(parts) == 1 or not is_apart and not any(map(_is_article, parts, full)):
        return []

    columns: list[Area] = []
    for part, lengths in zip(parts, full):
        box = _around(part, band, place)
        inner = read_columns(part, box.place)
        if not inner and not is_apart and len(lengths) < ROWS:
            return []
        columns += [*inner, box]
    return columns


def _is_apart(parts: list[list[Row]]) -> bool:
    """并排的几块各写各的, 行和行高低对不上. 表格和并排的落款, 左右是一行一行对齐的"""

    for left, right in pairwise(parts):
        top, bottom = min(left[0][0].middle, right[0][0].middle), max(left[-1][0].middle, right[-1][0].middle)
        beside = [[row[0].middle for row in part if bottom <= row[0].middle <= top] for part in (left, right)]
        level = sum(any(abs(a - b) < 1 for b in beside[1]) for a in beside[0])
        if min(map(len, beside)) < ROWS or level * 3 > min(map(len, beside)):
            return False
    return True


def _around(rows: list[Row], band: list[Row] | None = None, place: tuple[float, ...] = ()) -> Area:
    """一栏占的地方, 并排的几栏上下一样高"""

    top, bottom = (band or rows)[0][0].top, (band or rows)[-1][0].bottom
    left = min(row[0].left for row in rows)
    return Area(left, bottom, max(row[-1].right for row in rows), top, (*place, -top, left))


def _is_article(rows: list[Row], full: list[float]) -> bool:
    """大半的字在写满了才换的行里"""

    return len(full) >= ROWS and sum(full) * 2 > sum(map(_width, rows))


def _spaces(row: Row) -> list[Gap]:
    """一行里空着的地方, 连同两头"""

    return [(float("-inf"), row[0].left), *_gaps(row, OVERHANG), (row[-1].right, float("inf"))]


def _follow(rows: list[Row], spaces: list[list[Gap]], gap: Gap) -> tuple[int, Gap]:
    """第一行里的空白贯穿几行, 剩下多宽"""

    for count, (last, row) in enumerate(pairwise(rows), 1):
        size = row[0].style.size
        shared = max(((max(gap[0], a), min(gap[1], b)) for a, b in spaces[count]), key=lambda space: space[1] - space[0])
        if shared[1] - shared[0] < OVERHANG * size or not _is_close(last, row):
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
        if row[-1].right > edge - (2 if is_wide(row[-1].text[-1]) else 4) * row[-1].style.size
        and (row[-1].text[-1].isalpha() or row[-1].text[-1] in "，、；,;-")
        and _width(row) > LENGTH * row[0].style.size
        and not _gaps(row, 2)
    ]


def _is_close(last: Row, row: Row) -> bool:
    """上下挨着"""

    return abs(last[0].middle - row[0].middle) < 3 * row[0].style.size


def _width(row: Row) -> float:
    return row[-1].right - row[0].left


def _gaps(row: Row, size: float) -> list[Gap]:
    """一行里空了这么多个字以上的地方"""

    return [(a.right, b.left) for a, b in pairwise(row) if b.left - a.right > size * b.style.size]
