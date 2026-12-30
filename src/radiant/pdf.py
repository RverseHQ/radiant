import re
from itertools import groupby

import pypdfium2.raw as pdfium
from pypdfium2 import PdfDocument, PdfiumError

from radiant.headings import Headings
from radiant.layout import Layouts
from radiant.lines import LEADER, Line, is_wide, read_tilted
from radiant.margins import Margins
from radiant.markdown import IMAGE, escape_start, inline, write_table
from radiant.package import ReadError
from radiant.page import read_page
from radiant.paragraphs import join
from radiant.spread import stitch, unframe
from radiant.tables import Item, Table, lines_in, read_items

BULLET = re.compile(rf"^[•●⚫◆■▪➢❖·{IMAGE}]\s*(?=[^{IMAGE}])")
"""项目符号, 认不出的图形在开头也是"""


def read(data: bytes) -> str:
    """把 PDF 读成 Markdown, 内容和人打开时看到的一致

    读不了就抛 ReadError
    """

    items, tilted = [], []
    try:
        for number, sheet in enumerate(PdfDocument(data), 1):
            page = read_page(sheet)
            items.append(read_items(page, number))
            tilted.append(read_tilted(page, number))
    except PdfiumError as e:
        raise ReadError("文件有密码" if e.err_code == pdfium.FPDF_ERR_PASSWORD else f"文件损坏: {e}") from e

    margins = Margins(items)
    parts = [margins.split(page) for page in items]
    bodies = [body for _, body, _ in parts]
    layouts = Layouts([lines_in(body) for body in bodies])
    bodies = unframe(bodies, layouts)
    stitch(bodies, layouts)
    blocks = join(bodies, layouts)
    headings = Headings([block for block in blocks if not isinstance(block, Table)], layouts)

    pages: list[list[str]] = [[] for _ in bodies]
    for block in blocks:
        if isinstance(block, Table):
            pages[block.page - 1].append(_write_table(block, layouts))
        else:
            pages[block[0].page - 1].append(headings.mark(block) + _write(block))

    document = []
    for number, (header, _, footer) in enumerate(parts, 1):
        document.append(f"<!-- 第 {number} 页 -->")
        document += _write_all(header, layouts) + pages[number - 1]
        document += _write_all([*footer, *margins.unwritten(tilted[number - 1])], layouts)
    return "\n\n".join(document) + "\n"


def _write_all(items: list[Item], layouts: Layouts) -> list[str]:
    """页眉页脚, 各行互不相接"""

    return [_write_table(item, layouts) if isinstance(item, Table) else _write([item]) for item in items]


def _write_table(table: Table, layouts: Layouts) -> str:
    """合并的格只在左上角写一次, 其余留空"""

    rows = []
    for cells in (table.header, table.cells):
        columns = sorted({cell.column for cell in cells})
        found: dict[int, list[str]] = {}
        for cell, items in cells.items():
            row = found.setdefault(cell.row, [""] * len(columns))
            row[columns.index(cell.column)] = _write_cell(items, layouts)
        rows += found.values()
    return write_table(rows)


def _write_cell(items: list[Item], layouts: Layouts) -> str:
    """格里的各段, 套着的表格一行算一段"""

    pages = [list(page) for _, page in groupby(items, key=lambda item: item.page)]
    paragraphs = []
    for block in join(pages, layouts):
        if isinstance(block, Table):
            paragraphs += [" | ".join(_write_cell(block.cells[cell], layouts) for cell in row) for row in block.rows]
        else:
            paragraphs.append(_write(block, in_cell=True))
    return "<br>".join(paragraphs)


def _write(paragraph: list[Line], in_cell: bool = False) -> str:
    """一段写成一行"""

    text = paragraph[0].text
    for line in paragraph[1:]:
        # 西文在空格处换行, 接回来要补上
        text += line.text if is_wide(text[-1]) or is_wide(line.text[0]) or text[-1] == "-" else " " + line.text
    text = text.encode("utf-16", "surrogatepass").decode("utf-16", "replace")  # 表情是分成两半读出来的
    text = LEADER.sub("\t", text)
    if BULLET.match(text):
        return "- " + inline(BULLET.sub("", text))
    return inline(text) if in_cell else escape_start(inline(text))
