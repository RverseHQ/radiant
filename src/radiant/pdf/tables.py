from dataclasses import dataclass, field
from itertools import groupby

from radiant.markdown import IMAGE
from radiant.pdf.areas import area_at
from radiant.pdf.box import Box
from radiant.pdf.characters import Character
from radiant.pdf.grid import Cell, Grid, distinct, read_grids
from radiant.pdf.lines import Line, alone, read_lines
from radiant.pdf.page import Page
from radiant.pdf.page_numbers import is_page_number
from radiant.pdf.rows import CLOSING
from radiant.pdf.ruled import read_ruled
from radiant.pdf.strokes import THIN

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
    columns: list[float] = field(init=False)
    """各列的左边, 跨页的表格各页一起数"""

    def __post_init__(self) -> None:
        self.columns = distinct([cell.left for cell in self.cells])

    @property
    def rows(self) -> list[list[Cell]]:
        """各行开头的格, 竖着合并的格算在最上面一行"""

        return [list(row) for _, row in groupby(self.cells, key=lambda cell: cell.row)]

    @property
    def text(self) -> str:
        """里面的字"""

        return " | ".join(line.text for line in self.lines)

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

    grids = read_grids(page.rules)
    grids = sorted([*grids, *read_ruled(page.rules, page.characters, grids)], key=lambda grid: grid.box.width * grid.box.height)
    contents = fill_cells(page, number, grids)
    for i, grid in enumerate(grids, 1):  # 从小到大, 套在格里的先读好
        box = grid.box
        cells = {cell: from_top(contents.get(cell, [])) for cell in grid.cells.values()}
        table = Table(box.left, box.bottom, box.right, box.top, number, cells)
        has_text = any(line.text != IMAGE for line in table.lines)  # 没有字的格子只是图形
        found = [table] if has_text else [item for items in cells.values() for item in items]
        contents.setdefault(innermost(grids[i:], box), []).extend(found)

    items = contents.get(None, [])
    is_drawn = page.has_drawings or len(page.rules) > 0 and not items
    if is_drawn and all(is_page_number(item.text) for item in items):
        items.append(alone(IMAGE, Box(0, 0, 0, 0), number))
    return from_top(items)


def fill_cells(page: Page, number: int, grids: list[Grid]) -> dict[Cell | None, list[Item]]:
    """各格里的行和图片, None 是不在表格里的"""

    characters: dict[Cell | None, list[Character]] = {} if grids else {None: page.characters}
    for c in page.characters if grids else []:
        # 行末的标点可以伸到边线外面, 看它从哪里开始
        place = Box(c.left, c.bottom, c.left + THIN, c.top) if c.text in CLOSING else c
        characters.setdefault(innermost(grids, place), []).append(c)

    contents: dict[Cell | None, list[Item]] = {cell: [*read_lines(some, number, cell)] for cell, some in characters.items()}
    for picture in page.pictures:
        cell = innermost(grids, picture)
        if cell and picture.width * picture.height > cell.width * cell.height:  # 盖在表格上的印章, 垫在下面的标志
            cell = None
        contents.setdefault(cell, []).append(alone(IMAGE, picture, number))
    return contents


def innermost(grids: list[Grid], box: Box) -> Cell | None:
    """正中落在哪一格里, 一层套一层时是最里面的, 不在表格里就没有"""

    x, y = box.center, box.middle
    return next((cell for grid in grids if (cell := grid.cell_at(x, y))), None)


def from_top(items: list[Item]) -> list[Item]:
    """从上往下排, 并排的几栏读完一栏再读下一栏"""

    areas = list(dict.fromkeys(line.area for line in items if isinstance(line, Line) and line.area))
    areas.sort(key=lambda area: area.width)

    def place(item: Item) -> tuple[float, ...]:
        area = item.area if isinstance(item, Line) and item.area else area_at(areas, item)
        return *(area.place if area else ()), -(item.top if isinstance(item, Table) else item.middle), item.left

    return sorted(items, key=place)
