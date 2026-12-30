from dataclasses import dataclass, field
from itertools import groupby

from radiant.grid import Cell, Grid, read_grids
from radiant.lines import Line, alone, read_lines
from radiant.markdown import IMAGE
from radiant.page import Box, Character, Page
from radiant.pictures import is_garbled, visible_pictures

type Item = Line | Table
"""从上往下读时遇到的东西"""


@dataclass(slots=True, eq=False)
class Table(Box):
    """画了线的表格在一页上的部分"""

    page: int
    cells: dict[Cell, list[Item]]
    """各格和里面的东西, 一行一行从左到右"""
    header: dict[Cell, list[Item]] = field(default_factory=dict)
    """前面的页上的表头, 这一页没有再印"""

    @property
    def rows(self) -> list[list[Cell]]:
        """各行开头的格, 竖着合并的格算在最上面一行"""

        return [list(row) for _, row in groupby(self.cells, key=lambda cell: cell.row)]

    @property
    def text(self) -> str:
        """里面的字, 印在页眉表格里的页码每页不同, 不算"""

        return " | ".join(line.text for line in self.lines if not line.is_page_number)

    @property
    def is_page_number(self) -> bool:
        return not self.text

    @property
    def lines(self) -> list[Line]:
        """里面所有的行"""

        return lines_in([item for items in self.cells.values() for item in items])

    def drop_row(self, row: list[Cell]) -> None:
        """去掉一行, 竖着合并到下面去的格留在下面"""

        end = max(cell.bottom for cell in row)
        for cell in row:
            del self.cells[cell]
            if cell.bottom < end:
                self.cells[Cell(cell.left, cell.bottom, cell.right, end, cell.row + 1, cell.column)] = []
        self.cells = dict(sorted(self.cells.items(), key=lambda pair: (pair[0].row, pair[0].column)))

    def part(self, cells: list[Cell]) -> Table:
        """只留下某几行"""

        bottom, top = min(cell.bottom for cell in cells), max(cell.top for cell in cells)
        return Table(self.left, bottom, self.right, top, self.page, {cell: self.cells[cell] for cell in cells})


def lines_in(items: list[Item]) -> list[Line]:
    """所有的行, 包括表格里的"""

    return [line for item in items for line in (item.lines if isinstance(item, Table) else [item])]


def read_items(page: Page, number: int) -> list[Item]:
    """第几页从上到下的各行、图片和表格, 只有图和认不出字的页是一张图片"""

    is_unreadable = is_garbled(page)
    grids = sorted(read_grids(page.rules), key=lambda grid: (grid.xs[-1] - grid.xs[0]) * (grid.ys[0] - grid.ys[-1]))

    def cell_at(x: float, y: float, outside: int = 0) -> Cell | None:
        """最里面的那一格, outside 是只看外面的几个表格"""

        return next((cell for grid in grids[outside:] if (cell := grid.cell_at(x, y))), None)

    characters: dict[Cell | None, list[Character]] = {}
    for c in [] if is_unreadable else page.characters:
        characters.setdefault(cell_at((c.left + c.right) / 2, c.middle), []).append(c)
    contents: dict[Cell | None, list[Item]] = {None: []}
    for cell, inside in characters.items():
        contents[cell] = [*read_lines(inside, number, cell)]
    for box in visible_pictures(page):
        contents.setdefault(cell_at((box.left + box.right) / 2, box.middle), []).append(alone(IMAGE, box, number))
    for i, grid in enumerate(grids, 1):  # 从里往外, 套在格里的先读好
        table = _table(grid, contents, number)
        if table:
            contents.setdefault(cell_at((table.left + table.right) / 2, table.middle, i), []).append(table)

    items = contents[None]
    if (page.has_drawings or is_unreadable) and all(isinstance(item, Line) and item.is_page_number for item in items):
        items.append(alone(IMAGE, Box(0, 0, 0, 0), number))
    return _sorted(items)


def _table(grid: Grid, contents: dict[Cell | None, list[Item]], number: int) -> Table | None:
    """格子加上里面的东西, 空的只是图形"""

    cells = {cell: _sorted(contents.get(cell, [])) for cell in grid.cells.values()}
    if not any(cells.values()):
        return None
    return Table(grid.xs[0], grid.ys[-1], grid.xs[-1], grid.ys[0], number, cells)


def _sorted(items: list[Item]) -> list[Item]:
    """从上往下排"""

    return sorted(items, key=lambda item: (-(item.top if isinstance(item, Table) else item.middle), item.left))
