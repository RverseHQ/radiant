from bisect import bisect
from itertools import pairwise, product
from statistics import median

from radiant.pdf.box import Box
from radiant.pdf.characters import Character
from radiant.pdf.grid import NEAR, Grid, Place, divide, join_rules
from radiant.pdf.rows import Row, gutters, inked, read_rows, split_row

LINES = 3
"""三线表: 顶上, 表头下面, 底下"""

APART = 0.5
"""两列之间至少空这么多个字"""

type Parts = list[Row]
"""一行里隔开的几段字"""


def read_ruled(rules: list[Box], characters: list[Character], grids: list[Grid]) -> list[Grid]:
    """只画了横线的表格, 各列从上下贯通的空白看出来"""

    found: list[Grid] = []
    for group in same_width(rules):
        lines = [line for line in group if not any(crosses(grid.box, line) for grid in [*grids, *found])]
        if len(lines) < LINES:
            continue
        left, right = lines[0].left - NEAR, lines[0].right + NEAR
        band = [c for c in characters if lines[-1].middle < c.middle < lines[0].middle and c.left < right]
        if any(c.left < edge < c.right for c in band for edge in (left, right)):  # 一句话里留的空, 也会上下排齐
            continue
        rows = read_parts([c for c in band if c.left > left])
        if sum(is_number(row[0]) for row in rows) * 2 > len(rows):  # 财务报表的线只画在数字下面, 名字在左边
            rows = read_parts(band)
        posts = [rule for rule in rules if rule.width < NEAR < rule.height]
        found += [grid for some, between in split_tables(lines, rows, posts) if (grid := read_grid(some, between))]
    return found


def same_width(rules: list[Box]) -> list[list[Box]]:
    """左右对齐的横线各有哪些, 从上往下, 多的在前面"""

    groups: list[list[Box]] = []
    for line in reversed(join_rules([rule for rule in rules if rule.height < NEAR < rule.width])):
        same = (g for g in groups if abs(g[0].left - line.left) < NEAR and abs(g[0].right - line.right) < NEAR)
        group = next(same, None)
        if group:
            group.append(line)
        else:
            groups.append([line])
    return sorted((group for group in groups if len(group) >= LINES), key=len, reverse=True)


def crosses(box: Box, line: Box) -> bool:
    """线的正中在这一块里"""

    return box.bottom - NEAR < line.middle < box.top + NEAR and box.left < line.right and line.left < box.right


def read_parts(characters: list[Character]) -> list[Parts]:
    return [split_row(inked(row), APART) for row in read_rows(characters)]


def is_number(part: Row) -> bool:
    """数字, 前面可以有括号或负号"""

    return any(c.text.isdigit() for c in part[:2])


def split_tables(lines: list[Box], rows: list[Parts], posts: list[Box]) -> list[tuple[list[Box], list[Parts]]]:
    """同样宽的横线可能是好几张表的, 从中间的标题、正文和有竖线的地方断开"""

    tables: list[tuple[list[Box], list[Parts]]] = [([lines[0]], [])]
    for above, below in pairwise(lines):
        band = [row for row in rows if below.middle < row[0][0].middle < above.middle]
        between = Box(above.left, below.middle + NEAR, above.right, above.middle - NEAR)
        is_drawn = any(map(between.touches, posts))
        size = max((part[0].style.size for row in band for part in row), default=0)
        is_split = sum(len(row) > 1 for row in band) * 2 >= len(band)
        if not is_drawn and (is_split or above.middle - below.middle < 3 * size):
            tables[-1][0].append(below)
            tables[-1][1].extend(band)
        else:
            tables.append(([below], []))
    return [table for table in tables if len(table[0]) >= LINES]


def read_grid(lines: list[Box], rows: list[Parts]) -> Grid | None:
    """几条横线之间的格子, 要有几行分得出两列以上"""

    split = [row for row in rows if len(row) > 1]
    if len(split) < LINES:
        return None
    left = min(lines[0].left, *(row[0][0].left for row in rows))
    xs = [left, *column_edges(split), lines[0].right]
    aligned = sum(start == end for row in split for start, end in {span(xs, part) for part in row})
    if len(xs) < 3 or aligned * 2 < len(split) * (len(xs) - 1):  # 图上的标注凑不满一半的格子
        return None

    ys = [lines[0].middle]
    crossed: set[Place] = set()
    """字跨过去的列界"""
    for above, row in pairwise([[], *rows]):
        middle = row[0][0].middle
        if above:
            rule = next((line.middle for line in lines if middle < line.middle < above[0][0].middle), None)
            is_wrapped = not rule and len(row) < len(above) and row[0][0].left > xs[1] and not is_number(row[0])
            if not is_wrapped:
                ys.append(rule or (middle + above[0][0].middle) / 2)
        for start, end in (span(xs, part) for part in row):
            crossed |= {(len(ys) - 1, column) for column in range(start + 1, end + 1)}
    ys.append(lines[-1].middle)
    places = set(product(range(len(ys) - 1), range(len(xs) - 1)))
    return divide(xs, ys, places, places - crossed)


def span(xs: list[float], part: Row) -> tuple[int, int]:
    """从第几列到第几列"""

    return bisect(xs, part[0].left) - 1, bisect(xs, part[-1].right) - 1


def column_edges(rows: list[Parts]) -> list[float]:
    """各列之间空白的正中。分得少的行不看, 多半是管着几列的表头"""

    usual = median(len(row) for row in rows)
    return [(a + b) / 2 for a, b in gutters([part for row in rows if len(row) >= usual for part in row], APART)]
