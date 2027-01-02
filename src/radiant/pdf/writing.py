import re
from bisect import bisect
from itertools import pairwise

from radiant.markdown import IMAGE, escape_start, inline, write_table
from radiant.pdf.glyphs import is_wide
from radiant.pdf.grid import NEAR
from radiant.pdf.layout import Layouts
from radiant.pdf.lines import LEADER
from radiant.pdf.paragraphs import Block, Paragraph, join
from radiant.pdf.tables import Item, Table

BULLET = re.compile(rf"^[•●⚫◆▪➢❖·{IMAGE}]\s*(?=[^{IMAGE}])")
"""项目符号, 认不出的图形在开头也是。■ 不算, 旁边往往有 □, 是勾选的意思"""

ROOM = 3
"""格里除了两边的空白还放得下一个字, 那就不是一个长词放不下才断开的"""


def write_block(block: Block, layouts: Layouts) -> str:
    return write_grid(block, layouts) if isinstance(block, Table) else write_paragraph(block)


def write_paragraph(paragraph: Paragraph, in_cell: bool = False) -> str:
    """一段写成一行"""

    text = paragraph.lines[0].text
    for above, line in pairwise(paragraph.lines):
        # 西文在空格处换行, 接回来要补上。有的软件在中文的行末也画一个空格, 那不算
        has_room = above.cell is not None and above.cell.width - above.width > ROOM * above.style.size
        is_apart = above.ends_in_space or has_room
        is_spaced = is_apart and above.text[-1] != "-" and not is_wide(above.text[-1]) and not is_wide(line.text[0])
        text += " " * is_spaced + line.text
    text = LEADER.sub("\t", text)
    mark = "#" * paragraph.level + " " * (paragraph.level > 0)
    if BULLET.match(text):
        return mark + "- " + inline(BULLET.sub("", text))
    return inline(text) if in_cell else mark + escape_start(inline(text))


def write_grid(table: Table, layouts: Layouts) -> str:
    """合并的格只在左上角写一次, 其余留空"""

    rows = []
    for cells in (table.header, table.cells):
        found: dict[int, list[str]] = {}
        for cell, items in cells.items():
            row = found.setdefault(cell.row, [""] * len(table.columns))
            row[bisect(table.columns, cell.left + NEAR) - 1] = write_cell(items, layouts)
        rows += found.values()
    return write_table(rows)


def write_cell(items: list[Item], layouts: Layouts) -> str:
    """格里的各段, 套着的表格一行算一段"""

    paragraphs = []
    for block in join(items, layouts):
        if isinstance(block, Table):
            paragraphs += [" | ".join(write_cell(block.cells[cell], layouts) for cell in row) for row in block.rows]
        else:
            paragraphs.append(write_paragraph(block, in_cell=True))
    return "<br>".join(paragraphs)


def write_margin(items: list[Item], layouts: Layouts) -> list[str]:
    """页眉页脚, 各行互不相接"""

    return [write_block(item if isinstance(item, Table) else Paragraph([item]), layouts) for item in items]
