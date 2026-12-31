from bisect import bisect_right
from collections.abc import Sequence
from itertools import pairwise
from typing import NamedTuple
from xml.etree.ElementTree import Element, SubElement

SAME_EDGE = 6
"""不同行的两条边差得比这还少, Word 就当成一条, 单位是二十分之一磅"""


NOT_MERGED = "", ""
"""没有合并的格"""


class Row(NamedTuple):
    """一行的设置, 旧格式都写在行尾"""

    edges: Sequence[int] = (0,)
    """各格的边, 比格多一条"""
    merges: Sequence[tuple[str, str]] = ()
    """各格横着和竖着的合并, 写法同 docx, 没合并的是空的"""
    identity: tuple[object, ...] = ()
    """整张表才有的设置, 紧挨着的两行有一样不同就是两张表"""


class Tables:
    """把一个接一个的段落归进表格的格子里, 表格可以套表格"""

    def __init__(self, body: Element) -> None:
        self.body = body
        self.open: list[Table] = []
        """现在所在的各层表格"""

    def add(self, paragraph: Element, depth: int, ends_cell: bool) -> None:
        """放下一个段落, depth 是它在第几层表格里, 0 是不在"""

        self.enter(depth)
        self.parent.append(paragraph)
        if depth and ends_cell:
            self.open[-1].end_cell()

    def end_row(self, depth: int, row: Row) -> None:
        """这一层表格的一行读完了"""

        self.enter(depth)
        self.open[-1].end_row(row)

    def hang(self, depth: int, paragraph: Element) -> None:
        """挂在行尾上的图形, 归到最后一格"""

        self.enter(depth)
        cells = self.open[-1].cells
        (cells[-1] if cells else self.parent).append(paragraph)

    def enter(self, depth: int) -> None:
        """进到或回到某一层表格"""

        self.leave(depth)
        while len(self.open) < depth:
            self.open.append(Table(self.parent))

    def leave(self, depth: int) -> None:
        """离开更深的表格"""

        while len(self.open) > depth:
            table = self.open.pop()
            table.finish()
            for cell in (*table.cells, table.cell):  # 没有行尾就不成一行, 里面是普通的段落
                self.parent.extend(cell)

    @property
    def is_in_row(self) -> bool:
        """最外层的一行读了几格, 还没完"""

        return bool(self.open and self.open[0].cells)

    @property
    def parent(self) -> Element:
        """现在往哪里放"""

        return self.open[-1].cell if self.open else self.body


class Table:
    """一张正在读的表格"""

    def __init__(self, parent: Element) -> None:
        self.parent = parent
        self.cell = Element("tc")
        self.cells: list[Element] = []
        """这一行读完的格"""
        self.rows: list[tuple[Element, Sequence[int]]] = []
        """读完的行和其中各格的边"""
        self.identity: tuple[object, ...] = ()
        """整张表才有的设置"""

    def end_cell(self) -> None:
        """一格读完了"""

        self.cells.append(self.cell)
        self.cell = Element("tc")

    def end_row(self, settings: Row) -> None:
        """一行读完了"""

        if not self.cells:
            return

        if settings.identity != self.identity:
            self.finish()
            self.identity = settings.identity

        row = Element("tr")
        edges = [*settings.edges[:1]]
        beside = ""  # 左边的格怎么合并的
        for n, (cell, (across, down)) in enumerate(zip(self.cells, [*settings.merges, *[NOT_MERGED] * len(self.cells)])):
            right = settings.edges[n + 1 : n + 2]
            if across == "continue" and beside:  # 并进了左边的格, 中间那条边也就没有了
                edges[-1:] = right or edges[-1:]
                continue
            beside = across
            edges += right
            about = SubElement(cell, "tcPr")
            if not right:  # 比定义的多出来, 不占列
                SubElement(about, "gridSpan", val="0")
            if down:
                SubElement(about, "vMerge", val=down)
            row.append(cell)
        self.rows.append((row, edges))
        self.cells = []

    def finish(self) -> None:
        """写出整张表。各行的边合起来才是表的列, 所以一格占几列要全部读完才知道"""

        grid: list[int] = []
        for edge in sorted({edge for _, edges in self.rows for edge in edges}):
            is_near = grid and edge - grid[-1] < SAME_EDGE
            if not is_near or any({edge, grid[-1]} <= {*edges} for _, edges in self.rows):
                grid.append(edge)

        if self.rows:
            SubElement(self.parent, "tbl").extend(row for row, _ in self.rows)
        for row, edges in self.rows:
            columns = [bisect_right(grid, edge) - 1 for edge in edges]
            for about, (left, right) in zip(row.iterfind("tc/tcPr"), pairwise(columns)):
                SubElement(about, "gridSpan", val=str(max(right - left, 1)))  # 写成没有宽度的格, Word 会撑开
            SubElement(SubElement(row, "trPr"), "gridBefore", val=str(columns[0]))
        self.rows = []
