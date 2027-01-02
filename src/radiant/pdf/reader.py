import re
from bisect import bisect
from itertools import chain, pairwise
from threading import Lock

import pypdfium2.raw as pdfium
from pypdfium2 import PdfDocument, PdfiumError, PdfPage

from radiant.errors import DamagedError, EncryptedError
from radiant.markdown import IMAGE, escape_start, inline, write_table
from radiant.pdf.garbled import hide_garbled
from radiant.pdf.glyphs import is_wide
from radiant.pdf.grid import NEAR
from radiant.pdf.headings import Headings
from radiant.pdf.layout import Layouts
from radiant.pdf.lines import LEADER, Line
from radiant.pdf.margins import Margins
from radiant.pdf.notes import read_separators, split_notes
from radiant.pdf.page import Box, Page, read_page
from radiant.pdf.paragraphs import join
from radiant.pdf.spread import stitch
from radiant.pdf.tables import Item, Table, lines_in, read_items
from radiant.pdf.watermarks import Watermarks

BULLET = re.compile(rf"^[•●⚫◆▪➢❖·{IMAGE}]\s*(?=[^{IMAGE}])")
"""项目符号, 认不出的图形在开头也是。■ 不算, 旁边往往有 □, 是勾选的意思"""

WRITTEN = {pdfium.FPDF_ANNOT_FREETEXT, pdfium.FPDF_ANNOT_STAMP, pdfium.FPDF_ANNOT_WIDGET}
"""写着字或者盖着图的批注"""

ROOM = 3
"""格里除了两边的空白还放得下一个字, 那就不是一个长词放不下才断开的"""


MOST_PAGES = 100_000
"""正常的文件远远用不到, 而几个字节就能说出有一百万页"""

PDFIUM = Lock()
"""pdfium 只能一个线程用, 几个一起用会读串, 还会让整个进程崩掉"""


def read(data: bytes) -> str:
    """把 PDF 读成 Markdown, 内容和人打开时看到的一致"""

    watermarks = Watermarks()
    with PDFIUM, _open_file(data) as file:
        file.init_forms()  # 有的表单只存了填的值, 画成什么样要现算
        if len(file) > MOST_PAGES:
            raise DamagedError("页数太多")
        items: list[list[Item]] = [[] for _ in range(len(file))]
        widths = [0.0] * len(file)
        separators: list[list[Box]] = [[] for _ in range(len(file))]
        for i in chain(range(len(file)), watermarks.missed()):  # 看到后面才认出水印的页, 最后重读一遍
            page = _read_page(file, i)
            watermarks.lift(page, i + 1)
            items[i] = read_items(page, i + 1)
            widths[i] = page.width
            separators[i] = read_separators(page)
        is_tagged = pdfium.FPDFCatalog_IsTagged(file)
    if not any(widths):
        raise DamagedError("没有一页读得出")

    margins = Margins(items, is_tagged)
    parts = [margins.split(page) for page in items]
    bodies = [body for _, body, _ in parts]
    layouts = Layouts([lines_in(body) for body in bodies], widths)
    bodies, notes = zip(*map(split_notes, bodies, separators), strict=True)
    bodies = stitch(list(bodies), layouts)
    blocks = join([item for body in bodies for item in body], layouts)
    headings = Headings(blocks, layouts)

    pages: list[list[str]] = [[] for _ in bodies]
    for block in blocks:
        if isinstance(block, Table):
            pages[block.page - 1].append(_write_table(block, layouts))
        elif block:  # 并到上一行标题里的就空了
            pages[block[0].page - 1].append(headings.mark(block) + _write(block))

    document = []
    for number, ((header, _, footer), below) in enumerate(zip(parts, notes, strict=True), 1):
        document.append(f"<!-- 第 {number} 页 -->")
        document += _write_all(header, layouts) + pages[number - 1]
        document += [_write(block) for block in join(below, layouts) if not isinstance(block, Table)]
        document += _write_all([*footer, *watermarks.first_seen(number)], layouts)
    # pdfium 把超出两个字节的字拆成两半给出来
    return ("\n\n".join(document) + "\n").encode("utf-16", "surrogatepass").decode("utf-16", "replace")


def _open_file(data: bytes) -> PdfDocument:
    try:
        return PdfDocument(data)
    except PdfiumError as e:
        if e.err_code == pdfium.FPDF_ERR_PASSWORD:
            raise EncryptedError("文件有密码") from e
        if e.err_code == pdfium.FPDF_ERR_SECURITY:
            raise EncryptedError("文件的加密方式不支持") from e
        raise


def _read_page(file: PdfDocument, i: int) -> Page:
    """坏掉的页打开时是空白, 当成认不出的图"""

    try:
        page = read_page(_open(file, i))
    except PdfiumError:
        return Page(0, [], [], [], [], [], has_drawings=True)
    hide_garbled(page)
    return page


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
        found: dict[int, list[str]] = {}
        for cell, items in cells.items():
            row = found.setdefault(cell.row, [""] * len(table.columns))
            row[bisect(table.columns, cell.left + NEAR) - 1] = _write_cell(items, layouts)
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
        has_room = above.cell is not None and above.cell.width - above.width > ROOM * above.style.size
        is_apart = above.ends_in_space or has_room
        is_spaced = is_apart and above.text[-1] != "-" and not is_wide(above.text[-1]) and not is_wide(line.text[0])
        text += " " * is_spaced + line.text
    text = LEADER.sub("\t", text)
    if BULLET.match(text):
        return "- " + inline(BULLET.sub("", text))
    return inline(text) if in_cell else escape_start(inline(text))
