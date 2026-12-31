import struct
from bisect import bisect_right
from itertools import pairwise
from xml.etree.ElementTree import Element, SubElement

from radiant.doc.settings import Settings

SAME_EDGE = 6
"""不同行的两条边差得比这还少, Word 就当成一条, 单位是二十分之一磅"""


class Tables:
    """把一个接一个的段落归进表格的格子里, 表格可以套表格"""

    def __init__(self, body: Element) -> None:
        self.body = body
        self.open: list[Table] = []
        """现在所在的各层表格"""

    def add(self, paragraph: Element, settings: Settings, is_cell_mark: bool) -> None:
        """放下一个段落, 行尾也是一个段落, 只带着这一行的设置"""

        depth = settings.get("depth", settings.get("in_table", 0)) & 0xFF  # 坏文件里可能写着几百万层
        self.leave(depth)
        while len(self.open) < depth:
            self.open.append(Table(self.parent))
        if depth and (settings.get("ends_row") or settings.get("ends_inner_row")):
            self.open[-1].end_row(settings)
            return

        self.parent.append(paragraph)
        if depth:
            self.open[-1].frame = settings.get("frame_x", 0), settings.get("frame_y", 0)
            if is_cell_mark or settings.get("ends_inner_cell"):
                self.open[-1].end_cell()

    def leave(self, depth: int) -> None:
        """离开更深的表格"""

        while len(self.open) > depth:
            table = self.open.pop()
            table.finish()
            for cell in (*table.cells, table.cell):  # 没有行尾的不是表格, 但字还是要留下
                table.parent.extend(cell)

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
        self.rows: list[tuple[Element, tuple[int, ...]]] = []
        """读完的行和其中各格的边"""
        self.identity: tuple[int, ...] = ()
        """整张表才有的设置"""
        self.frame = 0, 0
        """老文件把浮动的表格放在图文框里, 位置写在每个段落上, 这里是刚读完的那段的"""

    def end_cell(self) -> None:
        """一格读完了"""

        self.cells.append(self.cell)
        self.cell = Element("tc")

    def end_row(self, settings: Settings) -> None:
        """一行读完了, 各格的边和合并写在行尾"""

        # 紧挨着的两行, 样式, 浮动的位置, 列宽随不随内容, 有一样不同就是两张表
        style, x, y, fits_content = (settings.get(name, 0) for name in ("table_style", "x", "y", "fits_content"))
        identity = style, fits_content, *((x, y) if x or y else self.frame)
        if identity != self.identity:
            self.finish()
            self.identity = identity

        layout = settings.get("cells", bytes(3))
        count = layout[0]
        edges = struct.unpack_from(f"<{count + 1}h", layout, 1)
        merges = [*layout[3 + count * 2 :: 20], *bytes(len(self.cells))]  # 每格 20 个字节, 开头是合并

        row = Element("tr")
        for cell, merge in zip(self.cells, merges):
            about = SubElement(cell, "tcPr")
            if merge & 2:  # 并进了左边的格。规范把它和 1 写反了
                SubElement(about, "hMerge", val="continue")
            if merge & 0x20:
                SubElement(about, "vMerge", val="restart" if merge & 0x40 else "continue")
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
                SubElement(about, "gridSpan", val=str(right - left))
            SubElement(SubElement(row, "trPr"), "gridBefore", val=str(columns[0]))
        self.rows = []
