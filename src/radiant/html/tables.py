from dataclasses import dataclass, field
from functools import cache
from xml.etree.ElementTree import Element, SubElement

COLUMNS = 63
"""Word 的表格最多这么多列"""


@dataclass
class Cell:
    """一格"""

    element: Element = field(default_factory=lambda: Element("tc"))
    columns: int = 1
    rows: int = 1
    is_loose: bool = True
    """还没有遇到自己的标签, 只是先装着散在格子外面的字"""


class Table:
    """一张正在读的表格"""

    def __init__(self, parent: Element) -> None:
        self.element = SubElement(parent, "tbl")
        self.rows: list[list[Cell]] = []

    def start_cell(self, columns: int, rows: int) -> Element:
        """新的一格, 前面散着的字归这一格"""

        if not self.last_cell().is_loose:
            self.rows[-1].append(Cell())
        cell = self.last_cell()
        cell.columns, cell.rows, cell.is_loose = columns, rows, False
        return cell.element

    def last_cell(self) -> Cell:
        """最后一格, 格子外面的字都归它"""

        if not self.rows:
            self.rows.append([])
        if not self.rows[-1]:
            self.rows[-1].append(Cell())
        return self.rows[-1][-1]

    def finish(self) -> None:
        """写出整张表"""

        self.last_cell()  # 空的表格在 Word 里是一格
        above: dict[int, Cell] = {}
        """从上面伸下来的格, 按所在的列找"""
        for cells in self.rows:
            row = SubElement(self.element, "tr")
            waiting = cells[::-1] or [Cell()]  # 没有格的行也占一格, 上面伸下来的占满时就多出一列
            below = {}
            column = 0
            while waiting or max(above, default=-1) >= column:
                if column in above:
                    columns, rows = above[column].columns, above[column].rows
                    row.append(covered(columns))
                else:
                    cell = waiting.pop() if waiting else Cell()
                    columns, rows = cell.columns, cell.rows
                    row.append(merge(cell.element, columns, "restart"))
                if rows > 1 and column < COLUMNS:
                    below[column] = Cell(columns=columns, rows=rows - 1)
                column += columns
            above = below


def merge(cell: Element, columns: int, kind: str) -> Element:
    """写上一格占几列, kind 说明它是合并的开头还是被上面的格盖住"""

    about = SubElement(cell, "tcPr")
    SubElement(about, "gridSpan", val=str(columns))
    SubElement(about, "vMerge", val=kind)
    return cell


@cache
def covered(columns: int) -> Element:
    """被上面的格盖住的一格, 大家共用, 不然几个字节的一行就有几十格"""

    return merge(Element("tc"), columns, "continue")
