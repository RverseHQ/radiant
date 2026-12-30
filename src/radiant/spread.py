from itertools import pairwise
from statistics import mode

from radiant.grid import NEAR, Cell
from radiant.layout import Layouts
from radiant.lines import Line
from radiant.paragraphs import join
from radiant.tables import Item, Table, lines_in

type Part = tuple[Table, Cell]
"""一格在某一页上的部分"""


def unframe(pages: list[list[Item]], layouts: Layouts) -> list[list[Item]]:
    """拆掉只是边框的表格, 里面的东西一段一行"""

    while True:
        frames = {cell for run in _runs(pages) for _, cell in _framed(run, layouts)}
        if not frames:
            return pages
        pages = [[part for item in page for part in _taken_apart(item, frames)] for page in pages]


def stitch(pages: list[list[Item]], layouts: Layouts) -> None:
    """跨页的表格每页一张: 拆成两半的行并回前一页, 看得出是表头又没有再印的补上"""

    for first, *rest in _runs(pages):
        header = _header(first)
        above = first
        for table in rest:
            is_same = _is_near(_columns(table), _columns(first))
            is_printed = is_same and _texts(table, table.rows[: len(header)]) == _texts(first, header)
            if is_same and not is_printed and _stands_out(first, header):
                table.header = {cell: first.cells[cell] for row in header for cell in row}

            rows = table.rows[len(header) :] if is_printed else table.rows
            if rows and _is_split(above, table, rows[0], layouts):
                for upper, lower in zip(_bottom_row(above), rows[0], strict=True):
                    above.cells[upper] += table.cells[lower]
                table.drop_row(rows[0])
                if len(rows) == 1:  # 这一页只有那半行
                    table.cells = {}
                    continue
            above = table
    for page in pages:
        page[:] = [item for item in page if not isinstance(item, Table) or item.cells]


def _runs(pages: list[list[Item]]) -> list[list[Table]]:
    """各张表格在每一页上的部分, 前一页最后和后一页最前的两张左右对齐, 就是同一张"""

    runs: list[list[Table]] = []
    for above, page in pairwise([[], *pages]):
        for i, item in enumerate(page):
            if not isinstance(item, Table):
                continue
            last = above[-1] if above and i == 0 else None
            if isinstance(last, Table) and _is_near([last.left, last.right], [item.left, item.right]):
                runs[-1].append(item)
            else:
                runs.append([item])
    return runs


def _framed(run: list[Table], layouts: Layouts) -> list[Part]:
    """只是边框的那一格, 没有就是空的

    一格里不止一段, 旁边顶多有个标签, 字又比整张表其余的加起来还多, 它就是正文, 表格是给它镶的边
    """

    strands = _strands(run)
    longest = max(strands, key=_size)
    if _size(longest) * 2 <= sum(_size(strand) for strand in strands) or not all(_is_open(*part) for part in longest):
        return []
    paragraphs = join([table.cells[cell] for table, cell in longest], layouts)
    return longest if len(paragraphs) > 1 or len(strands) == 1 else []


def _size(strand: list[Part]) -> int:
    """一共多少字"""

    return sum(len(line.text) for table, cell in strand for line in lines_in(table.cells[cell]))


def _strands(run: list[Table]) -> list[list[Part]]:
    """每一格在各页上的部分。后一页开头顶多一格有字, 又和前一页最后的格上下对齐, 那是没写完接着写"""

    strands: list[list[Part]] = []
    for i, table in enumerate(run):
        above, top = _bottom_row(run[i - 1]) if i else [], _top_row(table)
        is_next = _is_aligned(above, top) and sum(bool(table.cells[cell]) for cell in top) <= 1
        for cell in table.cells:
            strand = next((s for s in strands if s[-1][1] is above[top.index(cell)]), None) if is_next and cell in top else None
            if strand:
                strand.append((table, cell))
            else:
                strands.append([(table, cell)])
    return strands


def _is_open(table: Table, cell: Cell) -> bool:
    """同一行里顶多还有一格, 高低也一样"""

    beside = [other for other in table.cells if other.bottom < cell.top and other.top > cell.bottom]
    return len(beside) <= 2 and all(other.row == cell.row and other.bottom == cell.bottom for other in beside)


def _taken_apart(item: Item, frames: set[Cell]) -> list[Item]:
    """拆开镶边的表格, 剩下的行还是表格"""

    if not isinstance(item, Table):
        return [item]

    parts: list[Item] = []
    rows: list[list[Cell]] = []
    for row in [*item.rows, []]:
        is_frame = any(cell in frames for cell in row)
        if rows and (is_frame or not row):
            parts.append(item.part([cell for kept in rows for cell in kept]))
            rows = []
        if is_frame:
            parts += [inside for cell in row for inside in item.cells[cell]]
        else:
            rows.append(row)
    return parts


def _is_split(above: Table, below: Table, lowers: list[Cell], layouts: Layouts) -> bool:
    """一行是不是被分页拆成了两半: 后一半行头空着, 只有一格有字, 或者有字的格都接着前一半的话"""

    uppers = _bottom_row(above)
    if not _is_aligned(uppers, lowers):
        return False

    pairs = [(above.cells[a], below.cells[b]) for a, b in zip(uppers, lowers, strict=True) if below.cells[b]]
    is_merged = len({cell.row for cell in uppers}) > 1  # 竖着合并的行头, 下面几行本来就空着
    if len(pairs) == 1 and above.cells[uppers[0]] and not below.cells[lowers[0]] and not is_merged:
        return True
    return len(pairs) > 0 and all(a and _continues(a, b, layouts) for a, b in pairs)


def _continues(above: list[Item], below: list[Item], layouts: Layouts) -> bool:
    """下面开头的话是接着上面说的"""

    return len(join([above, below], layouts)) < len(join([above], layouts)) + len(join([below], layouts))


def _header(table: Table) -> list[list[Cell]]:
    """表头: 从第一行起, 到每一栏都分出来为止"""

    columns = {cell.column for cell in table.cells}
    for i, (_, below) in enumerate(pairwise(table.rows), 1):
        rows = table.rows[:i]
        cells = [cell for row in rows for cell in row]
        if {cell.column for cell in cells} == columns and min(cell.bottom for cell in cells) >= below[0].top:
            return rows
    return []


def _stands_out(table: Table, header: list[list[Cell]]) -> bool:
    """表头和下面的行一眼看得出不同: 每格都有字, 而且和同一栏下面的字样子不同, 或者只有它格格居中"""

    heads = [line for row in header for cell in row for line in lines_in(table.cells[cell])]
    columns: dict[int, list[Line]] = {}
    for cell, items in table.cells.items():
        if cell.row >= len(header):
            columns.setdefault(cell.column, []).extend(lines_in(items))
    below = [line for lines in columns.values() for line in lines]
    if not below or not all(table.cells[cell] for row in header for cell in row):
        return False

    usual = {(column, mode(line.style for line in lines)) for column, lines in columns.items() if lines}
    if not any((line.cell.column, line.style) in usual for line in heads if line.cell):
        return True
    return all(map(_is_centered, heads)) and sum(map(_is_centered, below)) < len(below) / 2


def _is_centered(line: Line) -> bool:
    """在格里左右居中"""

    cell = line.cell
    return cell is not None and abs(line.left - cell.left - (cell.right - line.right)) < line.style.size


def _texts(table: Table, rows: list[list[Cell]]) -> list[list[str]]:
    """几行里各格的字"""

    return [["".join(line.text for line in lines_in(table.cells[cell])) for cell in row] for row in rows]


def _columns(table: Table) -> list[float]:
    """各栏的左边"""

    return sorted({cell.left for cell in table.cells})


def _top_row(table: Table) -> list[Cell]:
    """顶着上边的格"""

    return [cell for cell in table.cells if cell.top == table.top]


def _bottom_row(table: Table) -> list[Cell]:
    """挨着下边的格"""

    return [cell for cell in table.cells if cell.bottom == table.bottom]


def _is_aligned(above: list[Cell], below: list[Cell]) -> bool:
    """上下两行分成一样的格"""

    return _is_near(
        [x for cell in above for x in (cell.left, cell.right)], [x for cell in below for x in (cell.left, cell.right)]
    )


def _is_near(some: list[float], others: list[float]) -> bool:
    """两组位置一一对得上"""

    return len(some) == len(others) and all(abs(a - b) < NEAR for a, b in zip(some, others, strict=True))
