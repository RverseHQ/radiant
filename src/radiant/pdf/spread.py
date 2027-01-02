from collections.abc import Sequence
from itertools import pairwise, takewhile
from statistics import mode

from radiant.pdf.grid import NEAR, Cell, distinct
from radiant.pdf.layout import Layouts
from radiant.pdf.lines import Line
from radiant.pdf.paragraphs import join
from radiant.pdf.tables import Item, Table, lines_in


def stitch(pages: Sequence[list[Item]], layouts: Layouts) -> list[list[Table]]:
    """接上跨页的表格: 被拆开的行并好, 各页的列对齐, 补上没有再印的表头。给出每张表格在各页上的部分"""

    tables = parts_of_tables(pages)
    for parts in tables:
        mend(parts, layouts)
        repeat_header(parts)
        share_columns(parts)
    return tables


def parts_of_tables(pages: Sequence[list[Item]]) -> list[list[Table]]:
    """前一页最后和后一页最前的两张左右对齐, 就是同一张"""

    tables: list[list[Table]] = []
    for above, page in pairwise([[], *pages]):
        for i, item in enumerate(page):
            if not isinstance(item, Table):
                continue
            last = above[-1] if above and i == 0 else None
            if isinstance(last, Table) and is_near([last.left, last.right], [item.left, item.right]):
                tables[-1].append(item)
            else:
                tables.append([item])
    return tables


def mend(parts: list[Table], layouts: Layouts) -> None:
    """被分页拆成两半的行并回前一页"""

    first, *rest = parts
    header = header_of(first)
    above = first
    for table in rest:
        rows = table.rows[len(header) if is_printed(header, first, table) else 0 :]
        if rows and is_split(above, table, rows[0], layouts):
            for upper, lower in zip(bottom_row(above), rows[0], strict=True):
                for item in table.cells[lower]:
                    if isinstance(item, Line):
                        item.cell = upper
                above.cells[upper] += table.cells[lower]
            table.drop_row(rows[0])
            if len(rows) == 1:  # 这一页只有那半行
                table.cells = {}
                continue
        above = table


def share_columns(parts: list[Table]) -> None:
    """有的页少画几条竖线, 各页一起数才对得上。各有各的竖线就是碰巧挨着的两张表"""

    for above, table in pairwise(parts):
        columns = distinct([*above.columns, *table.columns])
        if len(columns) == max(len(above.columns), len(table.columns)):
            above.columns[:] = columns
            table.columns = above.columns


def repeat_header(parts: list[Table]) -> None:
    """后面的页没有再印表头, 就补上"""

    first, *rest = parts
    header = header_of(first)
    if not stands_out(first, header):
        return
    for table in rest:
        if table.cells and is_near(table.columns, first.columns) and not is_printed(header, first, table):
            table.header = {cell: first.cells[cell] for row in header for cell in row}


def is_split(above: Table, below: Table, lowers: list[Cell], layouts: Layouts) -> bool:
    """一行是不是被分页拆成了两半: 后一半的行头空着, 或者是前一半行头的尾巴, 又顶多一格有字, 或者有一格接着前一半的话"""

    uppers = bottom_row(above)
    if not is_aligned(uppers, lowers):
        return False

    head, tail = above.cells[uppers[0]], below.cells[lowers[0]]
    if len(lowers) > 1 and tail and not (head and is_tail(head, tail) and continues(head, tail, layouts)):
        return False

    pairs = [(above.cells[a], below.cells[b]) for a, b in zip(uppers, lowers, strict=True) if below.cells[b]]
    reads_on = [bool(a) and continues(a, b, layouts) for a, b in pairs]
    # 竖着合并的行头, 下面几行本来就空着, 所以要每一格都接得上
    is_merged = len({cell.row for cell in uppers}) > 1 or len({cell.bottom for cell in lowers}) > 1
    return all(reads_on) if is_merged else len(pairs) <= 1 or any(reads_on)


def is_tail(head: list[Item], tail: list[Item]) -> bool:
    """行头没写完的尾巴比前面短, 一样宽或者数字开头的是下一行的行头, 比如“拟稿人”和“联系人”"""

    above, below = lines_in(head)[-1], lines_in(tail)
    return below[-1].width < above.width - above.style.size and not below[0].text[0].isdigit()


def continues(above: list[Item], below: list[Item], layouts: Layouts) -> bool:
    """下面开头的话是接着上面说的, 只看上面的最后一页: 每页一个大框的文件, 前面的页都并在上面这一格里"""

    page = above[-1].page
    above = [*takewhile(lambda item: item.page == page, reversed(above))][::-1]
    return len(join([*above, *below], layouts)) < len(join(above, layouts)) + len(join(below, layouts))


def header_of(table: Table) -> list[list[Cell]]:
    """表头: 从第一行起, 到每一列都分出来为止"""

    missing = {cell.column for cell in table.cells}
    for i, row in enumerate(table.rows[:-1], 1):
        missing -= {cell.column for cell in row}
        if not missing:
            return table.rows[:i]
    return []


def is_printed(header: list[list[Cell]], first: Table, table: Table) -> bool:
    """这一页又印了一遍表头"""

    return texts_of(table, table.rows[: len(header)]) == texts_of(first, header)


def stands_out(table: Table, header: list[list[Cell]]) -> bool:
    """表头和下面的行一眼看得出不同: 和同一列下面的字样子不同"""

    heads = [line for row in header for cell in row for line in lines_in(table.cells[cell])]
    columns: dict[int, list[Line]] = {}
    for cell, items in table.cells.items():
        if cell.row >= len(header):
            columns.setdefault(cell.column, []).extend(lines_in(items))

    usual = {(column, mode(line.style for line in lines)) for column, lines in columns.items() if lines}
    return not any((line.cell.column, line.style) in usual for line in heads if line.cell)


def texts_of(table: Table, rows: list[list[Cell]]) -> list[list[str]]:
    """几行里各格的字"""

    return [["".join(line.text for line in lines_in(table.cells[cell])) for cell in row] for row in rows]


def bottom_row(table: Table) -> list[Cell]:
    """挨着下边的格"""

    return [cell for cell in table.cells if cell.bottom == table.bottom]


def is_aligned(above: list[Cell], below: list[Cell]) -> bool:
    """上下两行分成一样的格"""

    return is_near(
        [x for cell in above for x in (cell.left, cell.right)], [x for cell in below for x in (cell.left, cell.right)]
    )


def is_near(some: list[float], others: list[float]) -> bool:
    """两组位置一一对得上"""

    return len(some) == len(others) and all(abs(a - b) < NEAR for a, b in zip(some, others, strict=True))
