import math
from itertools import pairwise
from statistics import mode

from radiant.pdf.grid import NEAR, Cell, distinct
from radiant.pdf.layout import Layouts
from radiant.pdf.lines import Line
from radiant.pdf.paragraphs import join
from radiant.pdf.tables import Item, Table, lines_in


def stitch(pages: list[list[Item]], layouts: Layouts) -> list[list[Item]]:
    """接上跨页的表格, 每页还是一张。只是边框的拆掉, 看得出是表头又没有再印的补上"""

    frames = set()
    length = _length([item for page in pages for item in page])
    for run in _runs(pages):
        _mend(run, layouts)
        frame = _frame(run, length, layouts)
        if frame:
            frames.add(frame)
        else:
            _repeat_header(run)
        _share_columns(run)
    return [[part for item in page for part in _taken_apart(item, frames)] for page in pages]


def _mend(run: list[Table], layouts: Layouts) -> None:
    """被分页拆成两半的行并回前一页"""

    header = _header(run[0])
    above = run[0]
    for table in run[1:]:
        rows = table.rows[_count_printed(run[0], header, table) :]
        if rows and _is_split(above, table, rows[0], layouts):
            for upper, lower in zip(_bottom_row(above), rows[0], strict=True):
                for item in table.cells[lower]:
                    if isinstance(item, Line):
                        item.cell = upper
                above.cells[upper] += table.cells[lower]
            table.drop_row(rows[0])
            if len(rows) == 1:  # 这一页只有那半行
                table.cells = {}
                continue
        above = table


def _share_columns(run: list[Table]) -> None:
    """有的页少画几条竖线, 各页一起数才对得上。各有各的竖线就是碰巧挨着的两张表"""

    for above, table in pairwise(run):
        columns = distinct([*above.columns, *table.columns])
        if len(columns) == max(len(above.columns), len(table.columns)):
            above.columns[:] = columns
            table.columns = above.columns


def _repeat_header(run: list[Table]) -> None:
    """后面的页没有再印表头, 就补上"""

    first, *rest = run
    header = _header(first)
    if not _stands_out(first, header):
        return
    for table in rest:
        if table.cells and _is_near(table.columns, first.columns) and not _count_printed(first, header, table):
            table.header = {cell: first.cells[cell] for row in header for cell in row}


def _count_printed(first: Table, header: list[list[Cell]], table: Table) -> int:
    """这一页又印了几行表头, 最上面的大标题可以不印"""

    if not _is_near(table.columns, first.columns):
        return 0
    texts = _texts(first, header)
    return next((n for n in range(len(header), 0, -1) if _texts(table, table.rows[:n]) == texts[-n:]), 0)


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


def _frame(run: list[Table], length: int, layouts: Layouts) -> Cell | None:
    """只是给正文镶的边, 正文是哪一格: 里面不止一段, 字比整张表其余的加起来还多, 旁边有标签的比全文其余的还多"""

    contents = [(table, cell) for table in run for cell in table.cells]
    sizes = {cell: _length(table.cells[cell]) for table, cell in contents}
    table, cell = max(contents, key=lambda pair: sizes[pair[1]])
    beside = sum(other.bottom < cell.top and other.top > cell.bottom for other in table.cells) - 1
    if beside > 1 or sizes[cell] * 2 <= (length if beside else sum(sizes.values())):
        return None
    return cell if len(join(table.cells[cell], layouts)) > 1 or len(sizes) == 1 else None


def _length(items: list[Item]) -> int:
    """有多少字"""

    return sum(len(line.text) for line in lines_in(items))


def _taken_apart(item: Item, frames: set[Cell]) -> list[Item]:
    """拆开镶边的表格, 剩下的行还是表格"""

    if not isinstance(item, Table):
        return [item]
    if frames.isdisjoint(item.cells):
        return [item] if item.cells else []  # 只有后半行的表格并走了就空了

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
    """一行是不是被分页拆成了两半: 后一半的行头空着, 或者是前一半行头的尾巴, 又顶多一格有字, 或者有一格接着前一半的话"""

    uppers = _bottom_row(above)
    if not _is_aligned(uppers, lowers):
        return False

    head, tail = above.cells[uppers[0]], below.cells[lowers[0]]
    if len(lowers) > 1 and tail and not (head and _is_tail(head, tail) and _reads_on(head, tail, layouts)):
        return False

    pairs = [(above.cells[a], below.cells[b]) for a, b in zip(uppers, lowers, strict=True) if below.cells[b]]
    reads_on = [bool(a) and _reads_on(a, b, layouts) for a, b in pairs]
    # 竖着合并的行头, 下面几行本来就空着, 所以要每一格都接得上
    is_merged = len({cell.row for cell in uppers}) > 1 or len({cell.bottom for cell in lowers}) > 1
    return all(reads_on) if is_merged else len(pairs) <= 1 or any(reads_on)


def _is_tail(head: list[Item], tail: list[Item]) -> bool:
    """行头没写完的尾巴比前面短, 一样宽或者数字开头的是下一行的行头, 比如“拟稿人”和“联系人”"""

    above, below = lines_in(head)[-1], lines_in(tail)
    return below[-1].width < above.width - above.style.size and not below[0].text[0].isdigit()


def _reads_on(above: list[Item], below: list[Item], layouts: Layouts) -> bool:
    """下面开头的话是接着上面说的"""

    return len(join([*above, *below], layouts)) < len(join(above, layouts)) + len(join(below, layouts))


def _header(table: Table) -> list[list[Cell]]:
    """表头: 从第一行起, 到每一栏都分出来为止"""

    rows = table.rows
    missing = {cell.column for cell in table.cells}
    bottom = math.inf
    for i, (row, below) in enumerate(pairwise(rows), 1):
        missing -= {cell.column for cell in row}
        bottom = min(bottom, *(cell.bottom for cell in row))
        if not missing and bottom >= below[0].top:
            return rows[:i]
    return []


def _stands_out(table: Table, header: list[list[Cell]]) -> bool:
    """表头和下面的行一眼看得出不同: 每格都有字, 而且和同一栏下面的字样子不同, 或者只有它格格居中"""

    heads = [line for row in header for cell in row for line in lines_in(table.cells[cell])]
    columns: dict[int, list[Line]] = {}
    for cell, items in table.cells.items():
        if cell.row >= len(header):
            columns.setdefault(cell.column, []).extend(lines_in(items))
    below = [line for lines in columns.values() for line in lines]
    if not all(table.cells[cell] for row in header for cell in row):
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
