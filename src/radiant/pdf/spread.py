import math
from collections.abc import Sequence
from itertools import groupby, pairwise, takewhile
from statistics import mode

from radiant.pdf.grid import NEAR, Cell, distinct
from radiant.pdf.layout import Layouts
from radiant.pdf.lines import Line
from radiant.pdf.paragraphs import join
from radiant.pdf.tables import Item, Table, lines_in


def stitch(pages: Sequence[list[Item]], layouts: Layouts) -> list[list[Item]]:
    """接上跨页的表格, 每页还是一张。只是边框的拆掉, 看得出是表头又没有再印的补上"""

    frames = set()
    length = length_of([item for page in pages for item in page])
    for run in chains(list(pages)):
        mend(run, layouts)
        frame = frame_of(run, length, layouts)
        if frame:
            frames.add(frame)
        else:
            repeat_header(run)
        share_columns(run)
    return [[part for item in page for part in taken_apart(item, frames)] for page in pages]


def mend(run: list[Table], layouts: Layouts) -> None:
    """被分页拆成两半的行并回前一页"""

    header = header_of(run[0])
    above = run[0]
    for table in run[1:]:
        rows = table.rows[count_printed(run[0], header, table) :]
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


def share_columns(run: list[Table]) -> None:
    """有的页少画几条竖线, 各页一起数才对得上。各有各的竖线就是碰巧挨着的两张表"""

    for above, table in pairwise(run):
        columns = distinct([*above.columns, *table.columns])
        if len(columns) == max(len(above.columns), len(table.columns)):
            above.columns[:] = columns
            table.columns = above.columns


def repeat_header(run: list[Table]) -> None:
    """后面的页没有再印表头, 就补上"""

    first, *rest = run
    header = header_of(first)
    if not stands_out(first, header):
        return
    for table in rest:
        if table.cells and is_near(table.columns, first.columns) and not count_printed(first, header, table):
            table.header = {cell: first.cells[cell] for row in header for cell in row}


def count_printed(first: Table, header: list[list[Cell]], table: Table) -> int:
    """这一页又印了几行表头, 最上面的大标题可以不印"""

    if not is_near(table.columns, first.columns):
        return 0
    texts = texts_of(first, header)
    return next((n for n in range(len(header), 0, -1) if texts_of(table, table.rows[:n]) == texts[-n:]), 0)


def chains(pages: list[list[Item]]) -> list[list[Table]]:
    """各张表格在每一页上的部分, 前一页最后和后一页最前的两张左右对齐, 就是同一张"""

    runs: list[list[Table]] = []
    for above, page in pairwise([[], *pages]):
        for i, item in enumerate(page):
            if not isinstance(item, Table):
                continue
            last = above[-1] if above and i == 0 else None
            if isinstance(last, Table) and is_near([last.left, last.right], [item.left, item.right]):
                runs[-1].append(item)
            else:
                runs.append([item])
    return runs


def frame_of(run: list[Table], length: int, layouts: Layouts) -> Cell | None:
    """只是给正文镶的边, 正文是哪一格: 里面不止一段或者整张表只有它, 字比整张表其余的加起来还多, 旁边有标签的比全文其余的还多"""

    contents = [(table, cell) for table in run for cell in table.cells]
    sizes = {cell: length_of(table.cells[cell]) for table, cell in contents}
    table, cell = max(contents, key=lambda pair: sizes[pair[1]])
    beside = sum(other.bottom < cell.top and other.top > cell.bottom for other in table.cells) - 1
    if beside > 1 or sizes[cell] * 2 <= (length if beside else sum(sizes.values())):
        return None
    return cell if len(join(table.cells[cell], layouts)) > 1 or len(sizes) == 1 else None


def length_of(items: list[Item]) -> int:
    """有多少字"""

    return sum(len(line.text) for line in lines_in(items))


def taken_apart(item: Item, frames: set[Cell]) -> list[Item]:
    """拆开镶边的表格, 剩下的行还是表格"""

    if not isinstance(item, Table):
        return [item]
    if frames.isdisjoint(item.cells):
        return [item] if item.cells else []  # 只有后半行的表格并走了就空了

    parts: list[Item] = []
    for is_frame, rows in groupby(item.rows, key=lambda row: not frames.isdisjoint(row)):
        cells = [cell for row in rows for cell in row]
        parts += [inside for cell in cells for inside in item.cells[cell]] if is_frame else [item.part(cells)]
    return parts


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


def stands_out(table: Table, header: list[list[Cell]]) -> bool:
    """表头和下面的行一眼看得出不同: 和同一栏下面的字样子不同"""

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
