from collections.abc import Sequence
from itertools import groupby

from radiant.pdf.grid import Cell
from radiant.pdf.layout import Layouts
from radiant.pdf.paragraphs import join
from radiant.pdf.tables import Item, Table, lines_in


def take_apart(pages: Sequence[list[Item]], tables: list[list[Table]], layouts: Layouts) -> list[list[Item]]:
    """只是给正文镶的边拆掉, 里面照正文读, 剩下的行还是表格"""

    length = length_of([item for page in pages for item in page])
    framed = {cell for parts in tables if (cell := framed_cell(parts, length, layouts))}
    return [
        [part for item in page for part in (split_table(item, framed) if isinstance(item, Table) else [item])] for page in pages
    ]


def framed_cell(parts: list[Table], length: int, layouts: Layouts) -> Cell | None:
    """正文是一张表的哪一格: 里面不止一段或者整张表只有它, 字比其余的加起来还多。旁边有标签的, 要比全文其余的还多"""

    sizes = {cell: length_of(items) for table in parts for cell, items in table.cells.items()}
    cell = max(sizes, key=lambda cell: sizes[cell])
    table = next(table for table in parts if cell in table.cells)
    beside = sum(other.bottom < cell.top and other.top > cell.bottom for other in table.cells) - 1
    if beside > 1 or sizes[cell] * 2 <= (length if beside else sum(sizes.values())):
        return None
    return cell if len(sizes) == 1 or len(join(table.cells[cell], layouts)) > 1 else None


def length_of(items: list[Item]) -> int:
    """有多少字"""

    return sum(len(line.text) for line in lines_in(items))


def split_table(table: Table, framed: set[Cell]) -> list[Item]:
    parts: list[Item] = []
    for is_framed, rows in groupby(table.rows, key=lambda row: not framed.isdisjoint(row)):
        cells = [cell for row in rows for cell in row]
        if is_framed:
            parts += [item for cell in cells for item in table.cells[cell]]
        else:
            parts.append(table if len(cells) == len(table.cells) else table.part(cells))
    return parts
