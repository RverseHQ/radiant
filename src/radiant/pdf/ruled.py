from bisect import bisect
from itertools import pairwise
from statistics import median

from radiant.pdf.grid import NEAR, Cell, Grid, Place, join_rules
from radiant.pdf.lines import read_rows
from radiant.pdf.page import Box, Character

LINES = 3
"""三线表: 顶上, 表头下面, 底下"""

BULLETS = "•●⚫◆■▪➢❖·"
"""项目符号, 和后面的字算在一起"""

type Run = list[Character]
"""一行里连着的字"""


def read_ruled(rules: list[Box], characters: list[Character], grids: list[Grid]) -> list[Grid]:
    """只画了横线的表格, 栏从上下贯通的空白看出来"""

    groups: list[list[Box]] = []
    for line in reversed(join_rules([rule for rule in rules if rule.height < NEAR < rule.width])):  # 从上往下
        same = (g for g in groups if abs(g[0].left - line.left) < NEAR and abs(g[0].right - line.right) < NEAR)
        group = next(same, None)
        if group:
            group.append(line)
        else:
            groups.append([line])
    groups = [group for group in groups if len(group) >= LINES]
    if not groups:
        return []

    posts = [rule for rule in rules if rule.width < NEAR < rule.height]
    found: list[Grid] = []
    for group in sorted(groups, key=len, reverse=True):
        lines = [line for line in group if not any(_overlaps(grid.box, line) for grid in [*grids, *found])]
        if len(lines) < LINES:
            continue
        left, right = lines[0].left - NEAR, lines[0].right + NEAR
        band = [c for c in characters if lines[-1].middle < c.middle < lines[0].middle and c.left < right]
        if any(c.left < edge < c.right for c in band for edge in (left, right)):  # 一句话里留的空, 也会上下排齐
            continue
        rows = _runs([c for c in band if c.left > left])
        if sum(_is_number(row[0]) for row in rows) * 2 > len(rows):  # 财务报表的线只画在数字下面, 名字在左边
            rows = _runs(band)
        found += [grid for part, some in _tables(lines, rows, posts) if (grid := _grid(part, some))]
    return found


def _is_number(run: Run) -> bool:
    """数字, 前面可以有括号或负号"""

    return any(c.text.isdigit() for c in run[:2])


def _overlaps(box: Box, line: Box) -> bool:
    """线的正中在这一块里"""

    return box.bottom - NEAR < line.middle < box.top + NEAR and box.left < line.right and line.left < box.right


def _runs(characters: list[Character]) -> list[list[Run]]:
    """各行, 空了半个字以上的地方断开"""

    rows = []
    for drawn in read_rows(characters):
        row = sorted((c for string in drawn for c in string if not c.text.isspace()), key=lambda c: c.left)
        runs = [[row[0]]]
        for last, c in pairwise(row):
            is_bullet = len(runs[-1]) == 1 and last.text in BULLETS
            if c.left - last.right > c.style.size / 2 and not is_bullet:
                runs.append([])
            runs[-1].append(c)
        rows.append(runs)
    return rows


def _tables(lines: list[Box], rows: list[list[Run]], posts: list[Box]) -> list[tuple[list[Box], list[list[Run]]]]:
    """同样宽的横线可能是好几张表的, 从中间的标题、正文和有竖线的地方断开"""

    tables: list[tuple[list[Box], list[list[Run]]]] = [([lines[0]], [])]
    for above, below in pairwise(lines):
        band = [row for row in rows if below.middle < row[0][0].middle < above.middle]
        is_drawn = any(
            post.bottom + NEAR < above.middle and below.middle + NEAR < post.top and above.left < post.left < above.right
            for post in posts
        )
        size = max((run[0].style.size for row in band for run in row), default=0)
        is_split = sum(len(row) > 1 for row in band) * 2 >= len(band)
        if not is_drawn and (is_split or above.middle - below.middle < 3 * size):
            tables[-1][0].append(below)
            tables[-1][1].extend(band)
        else:
            tables.append(([below], []))
    return [table for table in tables if len(table[0]) >= LINES]


def _grid(lines: list[Box], rows: list[list[Run]]) -> Grid | None:
    """几条横线之间的格子, 大半的行要分得出两栏以上"""

    split = [row for row in rows if len(row) > 1]
    if len(split) < LINES or len(split) * 2 < len(rows):
        return None
    left = min(lines[0].left, *(row[0][0].left for row in rows))
    xs = [left, *_gutters(split), lines[0].right]
    aligned = sum(start == end for row in split for start, end in {_span(xs, run) for run in row})
    if len(xs) < 3 or aligned * 2 < len(split) * (len(xs) - 1):  # 图上的标注凑不满一半的格子
        return None

    ys = [lines[0].middle]
    spans: list[set[tuple[int, int]]] = []
    """每一行的字各占第几栏到第几栏"""
    for i, row in enumerate(rows):
        middle = row[0][0].middle
        rule = next((line.middle for line in lines if i and middle < line.middle < rows[i - 1][0][0].middle), None)
        is_wrapped = i and not rule and len(row) < len(rows[i - 1]) and row[0][0].left > xs[1] and not _is_number(row[0])
        if not is_wrapped:
            spans.append(set())
            if i:
                ys.append(rule or (middle + rows[i - 1][0][0].middle) / 2)
        spans[-1] |= {_span(xs, run) for run in row}
    ys.append(lines[-1].middle)

    cells: dict[Place, Cell] = {}
    for r, taken in enumerate(spans):
        last = -1
        for c in range(len(xs) - 1):
            if c <= last:
                continue
            last = c
            for start, end in sorted(taken):
                if start <= last < end:
                    last = min(end, len(xs) - 2)
            cell = Cell(xs[c], ys[r + 1], xs[last + 1], ys[r], r, c)
            cells |= {(r, k): cell for k in range(c, last + 1)}
    return Grid(xs, ys, cells)


def _span(xs: list[float], run: Run) -> tuple[int, int]:
    """从第几栏到第几栏"""

    return bisect(xs, run[0].left) - 1, bisect(xs, run[-1].right) - 1


def _gutters(rows: list[list[Run]]) -> list[float]:
    """各栏之间空白的正中。栏分得少的行不看, 多半是管着几栏的表头"""

    usual = median(len(row) for row in rows)
    runs = sorted((run for row in rows if len(row) >= usual for run in row), key=lambda run: run[0].left)
    gutters, right = [], runs[0][-1].right
    for run in runs:
        if run[0].left - right > run[0].style.size / 2:
            gutters.append((right + run[0].left) / 2)
        right = max(right, run[-1].right)
    return gutters
