import math
from bisect import bisect
from dataclasses import dataclass
from itertools import pairwise
from operator import neg

from radiant.page import Box

NEAR = 4
"""两条线近到中间放不下字, 看上去就是同一条, 比如双线"""

FLAWS = 1 / 20
"""表格偶尔少画一段线, 流程图则到处围不成方格"""

type Place = tuple[int, int]
"""第几行第几列"""


@dataclass(slots=True, eq=False)
class Cell(Box):
    """表格里的一格, 合并的格算一格"""

    row: int
    column: int


@dataclass(slots=True)
class Grid:
    """连在一起的横线和竖线围成的格子"""

    xs: list[float]
    ys: list[float]
    """各条线的位置, 竖线从左往右, 横线从上往下"""
    cells: dict[Place, Cell]
    """相邻的线之间是哪一格, 合并的格占好几处"""

    @property
    def box(self) -> Box:
        """整个占的地方"""

        return Box(self.xs[0], self.ys[-1], self.xs[-1], self.ys[0])

    def cell_at(self, x: float, y: float) -> Cell | None:
        """这个位置在哪一格里"""

        return self.cells.get((bisect(self.ys, -y, key=neg) - 1, bisect(self.xs, x) - 1))


def read_grids(rules: list[Box]) -> list[Grid]:
    """页面上的线围成的格子"""

    across = _join([rule for rule in rules if rule.height < NEAR])
    down = [_flip(line) for line in _join([_flip(rule) for rule in rules if rule.width < NEAR])]
    grids = [_grid(*group) for group in _connected(across, down)]
    return [grid for grid in grids if grid]


def _flip(box: Box) -> Box:
    """横竖对调"""

    return Box(box.bottom, box.left, box.top, box.right)


def _join(rules: list[Box]) -> list[Box]:
    """每格各画一段的横线接成一条"""

    levels: list[list[Box]] = []
    for rule in sorted(rules, key=lambda rule: rule.middle):
        if levels and rule.middle - levels[-1][0].middle < NEAR:
            levels[-1].append(rule)
        else:
            levels.append([rule])

    lines: list[Box] = []
    for level in levels:
        middle = (level[0].middle + level[-1].middle) / 2
        end = -math.inf
        for rule in sorted(level, key=lambda rule: rule.left):
            if rule.left > end + NEAR:
                lines.append(Box(rule.left, middle, rule.right, middle))
            end = lines[-1].right = max(end, rule.right)
    return [line for line in lines if line.width > NEAR]


def _connected(across: list[Box], down: list[Box]) -> list[tuple[list[Box], list[Box]]]:
    """碰在一起的横线和竖线归成一组"""

    groups: list[tuple[list[Box], list[Box]]] = [([], [line]) for line in down]
    for line in across:
        merged: tuple[list[Box], list[Box]] = [line], []
        apart = []
        for group in groups:
            if any(_touches(line, other) for other in group[1]):
                merged[0].extend(group[0])
                merged[1].extend(group[1])
            else:
                apart.append(group)
        groups = [*apart, merged] if merged[1] else apart
    return groups


def _touches(across: Box, down: Box) -> bool:
    is_beside = across.left - NEAR < down.left < across.right + NEAR
    return is_beside and down.bottom - NEAR < across.bottom < down.top + NEAR


def _grid(across: list[Box], down: list[Box]) -> Grid | None:
    """一组线围成的格子, 围不成方格的就没有, 比如流程图"""

    # 最外面的边可以不画, 线到哪里表格就到哪里
    lines = across + down
    xs = _distinct([min(line.left for line in lines), *(line.left for line in down), max(line.right for line in lines)])
    ys = _distinct([min(line.bottom for line in lines), *(line.bottom for line in across), max(line.top for line in lines)])
    ys.reverse()
    places = [(row, column) for row in range(len(ys) - 1) for column in range(len(xs) - 1)]
    walls = {place for line in across for place in _crossed(line, ys, _middles(xs))}
    fences = {(row, column) for line in down for column, row in _crossed(_flip(line), xs, _middles(ys))}

    cells: dict[Place, Cell] = {}
    for row, column in places:
        if (row, column) in cells:
            continue
        right, low = column + 1, row + 1
        while right < len(xs) - 1 and (row, right) not in fences and (row, right) not in cells:
            right += 1
        while low < len(ys) - 1 and not any((low, c) in walls or (low, c) in cells for c in range(column, right)):
            low += 1
        cell = Cell(xs[column], ys[low], xs[right], ys[row], row, column)
        cells |= {(r, c): cell for r in range(row, low) for c in range(column, right)}

    # 相邻的两处之间, 有线就该是两格, 没线就该是同一格
    above = [((r, c) in walls) != (cells[r - 1, c] is cell) for (r, c), cell in cells.items() if r]
    beside = [((r, c) in fences) != (cells[r, c - 1] is cell) for (r, c), cell in cells.items() if c]
    is_right = above + beside
    return Grid(xs, ys, cells) if cells and is_right.count(False) <= len(is_right) * FLAWS else None


def _crossed(line: Box, positions: list[float], middles: list[float]) -> list[Place]:
    """一条横线在第几条的位置, 经过哪几栏"""

    here = [i for i, position in enumerate(positions) if abs(line.bottom - position) < NEAR]
    return [(i, k) for i in here for k, middle in enumerate(middles) if line.left - NEAR < middle < line.right + NEAR]


def _middles(positions: list[float]) -> list[float]:
    """每两条线的正中"""

    return [(a + b) / 2 for a, b in pairwise(positions)]


def _distinct(positions: list[float]) -> list[float]:
    """去掉挨得很近的"""

    found: list[float] = []
    for position in sorted(positions):
        if not found or position - found[-1] > NEAR:
            found.append(position)
    return found
