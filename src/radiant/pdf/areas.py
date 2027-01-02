import math
from bisect import bisect, bisect_left
from dataclasses import dataclass
from itertools import groupby, pairwise
from operator import itemgetter

from radiant.pdf.box import Box
from radiant.pdf.characters import Character
from radiant.pdf.rows import FAR, Gap, Row, gutters, inked, split_row

GUTTER = 1
"""两栏之间至少空这么多个字, 比词间的空格宽得多"""

ROWS = 3
"""至少这么多行写满了才换的, 才看得出是一栏或者一块"""

LENGTH = 8
"""写满的行至少这么多个字, 再窄就是表格"""

NESTED = 3
"""最多套这么多层, 报纸就是。满纸散着的字能一直套下去"""

TRIES = 30
"""连着这么多处都切不开, 就不是分栏的。真的分栏最多到第十几处, 满纸散着的字有上万处"""


@dataclass(slots=True, eq=False)
class Area(Box):
    """分栏的一栏"""

    place: tuple[float, ...]
    """读的次序: 这一排栏的上边, 栏的左边。栏里套着栏就接着往后写"""


def read_areas(rows: list[Row]) -> list[Area]:
    """并排的各栏, 套在里面的排在前面"""

    return find_areas([trimmed(inked(row)) for row in rows], ()) if len(rows) >= ROWS else []


def find_areas(rows: list[Row], place: tuple[float, ...]) -> list[Area]:
    if len(place) >= NESTED * 2:
        return []

    areas: list[Area] = []
    first = 0
    spaces = [[(-math.inf, row[0].left), *gaps(row), (row[-1].right, math.inf)] for row in rows]
    tried: set[tuple[int, int]] = set()
    """表格里每一行的每个空白都会碰到同样的几行"""
    for i, row in enumerate(rows):
        for gap in openings(row, rows[min(i + 1, len(rows) - 1)]) if i >= first else []:
            down, gutter = follow(rows[i:], spaces[i:], gap)
            up, _ = follow(rows[first : i + 1][::-1], spaces[first : i + 1][::-1], gutter)
            band = i + 1 - up, i + down
            if band in tried or band[1] - band[0] < ROWS:
                continue
            if len(tried) == TRIES:
                return areas
            tried.add(band)
            found = split(rows[slice(*band)], place)
            if found:
                areas += found
                first = i + down
                tried.clear()
                break
    return areas


def trimmed(row: Row) -> Row:
    """逗号句号可以伸进栏间, 但只有左半边有墨"""

    return [
        Character(c.left, c.bottom, c.center, c.top, c.text, c.style) if c.text[-1] in "，。、；：）》”" else c for c in row
    ]


def area_at(areas: list[Area], box: Box) -> Area | None:
    """正中落在哪一栏里"""

    x, y = box.center, box.middle
    return next((area for area in areas if area.left <= x <= area.right and area.bottom <= y <= area.top), None)


def gaps(row: Row) -> list[Gap]:
    """一行里可能是栏间的空白"""

    return [(a[-1].right, b[0].left) for a, b in pairwise(split_row(row, GUTTER))]


def openings(row: Row, below: Row) -> list[Gap]:
    """栏间可能在哪里: 一行当中的空白。左右两栏高低错开时一行里只有一栏的字, 就看上下两行之间"""

    return gaps(row) + gaps([row[-1], below[0]]) + gaps([below[-1], row[0]])


def follow(rows: list[Row], spaces: list[list[Gap]], gap: Gap) -> tuple[int, Gap]:
    """第一行里的空白贯穿几行, 剩下多宽"""

    for count, (last, row) in enumerate(pairwise(rows), 1):
        beside = spaces[count]
        near = beside[bisect(beside, gap[0], key=itemgetter(1)) : bisect_left(beside, gap[1], key=itemgetter(0))]
        shared = max(((max(gap[0], a), min(gap[1], b)) for a, b in near), key=lambda space: space[1] - space[0], default=(0, 0))
        is_close = abs(last[0].middle - row[0].middle) < FAR * row[0].style.size
        if shared[1] - shared[0] < GUTTER * row[0].style.size or not is_close:
            return count, gap
        gap = shared
    return len(rows), gap


def split(band: list[Row], place: tuple[float, ...]) -> list[Area]:
    """从贯穿上下的空白切开几行字。每一栏都有几行写满了才换的, 或者各写各的, 不然就是表格或并排的落款"""

    edges = [right for _, right in gutters([part for row in band for part in split_row(row, GUTTER)], GUTTER)]
    if not edges:
        return []
    parts: list[list[Row]] = [[] for _ in range(len(edges) + 1)]
    for row in band:
        for i, piece in groupby(row, key=lambda c: bisect(edges, c.left)):
            parts[i].append(list(piece))

    areas: list[Area] = []
    has_own_rows = is_apart(parts)
    for part in parts:
        left, top = min(row[0].left for row in part), band[0][0].top
        area = Area(left, band[-1][0].bottom, max(row[-1].right for row in part), top, (*place, -top, left))
        inner = find_areas(part, area.place)
        if not inner and not has_own_rows and not is_prose(part):
            return []
        areas += [*inner, area]
    return areas


def is_apart(parts: list[list[Row]]) -> bool:
    """并排的几块各写各的, 行和行高低对不上。表格和并排的落款, 左右是一行一行对齐的"""

    for left, right in pairwise(parts):
        top, bottom = min(left[0][0].middle, right[0][0].middle), max(left[-1][0].middle, right[-1][0].middle)
        some, others = ([row[0].middle for row in part if bottom <= row[0].middle <= top] for part in (left, right))
        level = sum(any(abs(a - b) < 1 for b in others) for a in some)
        if min(len(some), len(others)) < ROWS or level * 3 > min(len(some), len(others)):
            return False
    return True


def is_prose(rows: list[Row]) -> bool:
    """有几行是写满了才换的: 话没说完, 中间不空, 也不太短"""

    edge = max(row[-1].right for row in rows)
    full = [
        row
        for row in rows
        if row[-1].right > edge - 2 * row[-1].style.size
        and stops_midway(row[-1].text)
        and row[-1].right - row[0].left > LENGTH * row[0].style.size
        and len(split_row(row, 2)) == 1
    ]
    return len(full) >= ROWS


def stops_midway(text: str) -> bool:
    """话停在半中间, 结尾是字或者逗号"""

    return text[-1].isalpha() or text[-1] in "，、；,;-"
