import re
from collections.abc import Iterator
from itertools import pairwise

import pypdfium2.raw as pdfium
from pypdfium2 import PdfDocument, PdfiumError, PdfPage

from radiant.errors import DamagedError, EncryptedError
from radiant.markdown import IMAGE, escape_start, inline, write_table
from radiant.pdf.headings import Headings
from radiant.pdf.layout import Layouts
from radiant.pdf.lines import LEADER, Line, is_wide, read_tilted
from radiant.pdf.margins import Margins
from radiant.pdf.page import Page, read_page
from radiant.pdf.paragraphs import join
from radiant.pdf.spread import stitch
from radiant.pdf.tables import Item, Table, lines_in, read_items

BULLET = re.compile(rf"^[•●⚫◆■▪➢❖·{IMAGE}]\s*(?=[^{IMAGE}])")
"""项目符号, 认不出的图形在开头也是"""

WRITTEN = {pdfium.FPDF_ANNOT_FREETEXT, pdfium.FPDF_ANNOT_STAMP, pdfium.FPDF_ANNOT_WIDGET}
"""写着字或者盖着图的批注"""


def read(data: bytes) -> str:
    """把 PDF 读成 Markdown, 内容和人打开时看到的一致"""

    try:
        file = PdfDocument(data)
    except PdfiumError as e:
        if e.err_code == pdfium.FPDF_ERR_PASSWORD:
            raise EncryptedError("文件有密码") from e
        raise
    file.init_forms()  # 有的表单只存了填的值, 画成什么样要现算

    items, tilted, widths = [], [], []
    for number, page in enumerate(_read_pages(file), 1):
        items.append(read_items(page, number))
        tilted.append(read_tilted(page, number))
        widths.append(page.width)

    margins = Margins(items)
    parts = [margins.split(page) for page in items]
    bodies = [body for _, body, _ in parts]
    layouts = Layouts([lines_in(body) for body in bodies], widths)
    bodies = stitch(bodies, layouts)
    blocks = join([item for body in bodies for item in body], layouts)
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


def _read_pages(file: PdfDocument) -> Iterator[Page]:
    """各页, 坏掉的打开时是空白, 当成认不出的图"""

    is_readable = False
    for i in range(len(file)):
        try:
            page = read_page(_open(file, i))
            is_readable = True
        except PdfiumError:
            page = Page(0, [], [], [], [], has_drawings=True)
        yield page
    if not is_readable:
        raise DamagedError("没有一页读得出")


def _open(file: PdfDocument, i: int) -> PdfPage:
    """批注框、印章和表单里填的字单独存着, 先画进页面里。圈圈画画的不要, 会和表格的线混在一起"""

    page = file[i]
    has_extra = False
    for k in reversed(range(pdfium.FPDFPage_GetAnnotCount(page))):
        annotation = pdfium.FPDFPage_GetAnnot(page, k)
        if pdfium.FPDFAnnot_GetSubtype(annotation) in WRITTEN:
            has_extra = True
        else:
            pdfium.FPDFPage_RemoveAnnot(page, k)
        pdfium.FPDFPage_CloseAnnot(annotation)
    if not has_extra:
        return page

    pdfium.FPDFPage_Flatten(page, pdfium.FLAT_NORMALDISPLAY)
    page.close()
    return file[i]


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

    paragraphs = []
    for block in join(items, layouts):
        if isinstance(block, Table):
            paragraphs += [" | ".join(_write_cell(block.cells[cell], layouts) for cell in row) for row in block.rows]
        else:
            paragraphs.append(_write(block, in_cell=True))
    return "<br>".join(paragraphs)


def _write(paragraph: list[Line], in_cell: bool = False) -> str:
    """一段写成一行"""

    text = paragraph[0].text
    for above, line in pairwise(paragraph):
        # 西文在空格处换行, 接回来要补上。有的软件在中文的行末也画一个空格, 那不算
        is_spaced = above.ends_in_space and not is_wide(above.text[-1]) and not is_wide(line.text[0])
        text += " " * is_spaced + line.text
    text = LEADER.sub("\t", text)
    if BULLET.match(text):
        return "- " + inline(BULLET.sub("", text))
    return inline(text) if in_cell else escape_start(inline(text))
