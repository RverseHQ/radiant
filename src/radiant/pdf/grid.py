import math
from bisect import bisect, bisect_left
from collections.abc import Iterable
from dataclasses import dataclass
from itertools import pairwise, product
from operator import neg

from radiant.pdf.box import Box

NEAR = 4
"""两条线近到中间放不下字, 看上去就是同一条, 比如双线"""

FLAWS = 1 / 20
"""表格偶尔少画一段线, 流程图则到处围不成方格"""

SIDES = 4
"""至少四条线才围得出一格, 更少的是页眉下面的横线之类"""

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

    across = join_rules([rule for rule in rules if rule.height < NEAR])
    down = [flip(line) for line in join_rules([flip(rule) for rule in rules if rule.width < NEAR])]
    grids = [make_grid(*group) for group in connected(across, down)]
    return [grid for grid in grids if grid]


def flip(box: Box) -> Box:
    """横竖对调"""

    return Box(box.bottom, box.left, box.top, box.right)


def join_rules(rules: list[Box]) -> list[Box]:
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


def connected(across: list[Box], down: list[Box]) -> list[tuple[list[Box], list[Box]]]:
    """碰在一起的横线和竖线归成一组"""

    xs = [line.left for line in down]  # 竖线已经从左往右排好
    groups: dict[Box, tuple[list[Box], list[Box]]] = {line: ([], [line]) for line in down}
    """每条竖线在哪一组"""
    for line in across:
        near = down[bisect(xs, line.left - NEAR) : bisect_left(xs, line.right + NEAR)]
        touched = distinct_groups(groups[other] for other in near if other.bottom - NEAR < line.bottom < other.top + NEAR)
        if not touched:
            continue
        largest, *others = sorted(touched, key=lambda group: -len(group[1]))
        largest[0].append(line)
        for group in others:
            largest[0].extend(group[0])
            largest[1].extend(group[1])
            groups |= dict.fromkeys(group[1], largest)
    return distinct_groups(groups.values())


def distinct_groups[T](groups: Iterable[T]) -> list[T]:
    """同一组只留一次"""

    return list({id(group): group for group in groups}.values())


def make_grid(across: list[Box], down: list[Box]) -> Grid | None:
    """一组线围成的格子, 围不成方格的就没有, 比如流程图"""

    if len(across) + len(down) < SIDES:
        return None

    xs = positions_of([line.left for line in down], across)
    ys = positions_of([line.bottom for line in across], [flip(line) for line in down])[::-1]
    walls = {place for line in across for place in crossed(line, ys, middles_of(xs))}
    fences = {(row, column) for line in down for column, row in crossed(flip(line), xs, middles_of(ys))}
    grid = divide(xs, ys, walls, fences)

    # 相邻的两处之间, 有线就该是两格, 没线就该是同一格
    above = [((r, c) in walls) != (grid.cells[r - 1, c] is cell) for (r, c), cell in grid.cells.items() if r]
    beside = [((r, c) in fences) != (grid.cells[r, c - 1] is cell) for (r, c), cell in grid.cells.items() if c]
    is_right = above + beside
    return grid if grid.cells and is_right.count(False) <= len(is_right) * FLAWS else None


def divide(xs: list[float], ys: list[float], walls: set[Place], fences: set[Place]) -> Grid:
    """分成格子, 上边没有线的和上面合并, 左边没有线的和左边合并"""

    cells: dict[Place, Cell] = {}
    for row, column in product(range(len(ys) - 1), range(len(xs) - 1)):
        if (row, column) in cells:
            continue
        right, low = column + 1, row + 1
        while right < len(xs) - 1 and (row, right) not in fences:
            right += 1
        while low < len(ys) - 1 and not any((low, c) in walls for c in range(column, right)):
            low += 1
        cell = Cell(xs[column], ys[low], xs[right], ys[row], row, column)
        cells |= {place: cell for place in product(range(row, low), range(column, right))}
    return Grid(xs, ys, cells)


def positions_of(lines: list[float], crossing: list[Box]) -> list[float]:
    """一个方向的线的位置。最外面的边可以不画, 有两条线伸到哪里表格就到哪里, 只有一条的是流程图的箭头"""

    start = sorted(line.left for line in crossing)[:2][-1]
    end = sorted(line.right for line in crossing)[-2:][0]
    return distinct([min(start, *lines), *lines, max(end, *lines)])


def crossed(line: Box, positions: list[float], middles: list[float]) -> list[Place]:
    """一条横线在第几条的位置, 经过哪几列"""

    here = [i for i, position in enumerate(positions) if abs(line.bottom - position) < NEAR]
    return [(i, k) for i in here for k, middle in enumerate(middles) if line.left < middle < line.right]


def middles_of(positions: list[float]) -> list[float]:
    """每两条线的正中"""

    return [(a + b) / 2 for a, b in pairwise(positions)]


def distinct(positions: list[float]) -> list[float]:
    """去掉挨得很近的"""

    found: list[float] = []
    for position in sorted(positions):
        if not found or position - found[-1] > NEAR:
            found.append(position)
    return found
