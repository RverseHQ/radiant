from dataclasses import dataclass, field
from itertools import chain

import pypdfium2.raw as pdfium
from pypdfium2 import PdfDocument, PdfiumError

from radiant.errors import DamagedError
from radiant.pdf.box import Box
from radiant.pdf.files import PDFIUM, open_file, open_page
from radiant.pdf.garbled import hide_garbled
from radiant.pdf.headings import Headings
from radiant.pdf.layout import Layouts
from radiant.pdf.margins import Margins
from radiant.pdf.notes import read_separators, split_notes
from radiant.pdf.page import Page, read_page
from radiant.pdf.paragraphs import join
from radiant.pdf.spread import stitch
from radiant.pdf.tables import Item, Table, lines_in, read_items
from radiant.pdf.watermarks import Watermarks
from radiant.pdf.writing import write_grid, write_margin, write_paragraph


def read(data: bytes) -> str:
    """把 PDF 读成 Markdown, 内容和人打开时看到的一致"""

    watermarks = Watermarks()
    with PDFIUM, open_file(data) as file:
        sheets = read_sheets(file, watermarks)
        is_tagged = pdfium.FPDFCatalog_IsTagged(file)
    if not any(sheet.width for sheet in sheets):
        raise DamagedError("没有一页读得出")

    margins = Margins([sheet.items for sheet in sheets], is_tagged)
    headers, bodies, footers = zip(*(margins.split(sheet.items) for sheet in sheets), strict=True)
    layouts = Layouts([lines_in(body) for body in bodies], [sheet.width for sheet in sheets])
    bodies, notes = zip(*(split_notes(body, sheet.separators) for body, sheet in zip(bodies, sheets, strict=True)), strict=True)
    blocks = join(list(chain(*stitch(bodies, layouts))), layouts)
    headings = Headings(blocks, layouts)

    pages: list[list[str]] = [[] for _ in sheets]
    for block in blocks:
        if isinstance(block, Table):
            pages[block.page - 1].append(write_grid(block, layouts))
        elif block:  # 并到上一行标题里的就空了
            pages[block[0].page - 1].append(headings.mark(block) + write_paragraph(block))

    document = []
    for number, (header, page, note, footer) in enumerate(zip(headers, pages, notes, footers, strict=True), 1):
        document += [f"<!-- 第 {number} 页 -->", *write_margin(header, layouts), *page]
        document += [write_paragraph(block) for block in join(note, layouts) if not isinstance(block, Table)]
        document += write_margin([*footer, *watermarks.first_seen(number)], layouts)
    # pdfium 把超出两个字节的字拆成两半给出来
    return ("\n\n".join(document) + "\n").encode("utf-16", "surrogatepass").decode("utf-16", "replace")


@dataclass(slots=True)
class Sheet:
    """一页上从上到下有什么"""

    width: float = 0
    items: list[Item] = field(default_factory=list)
    separators: list[Box] = field(default_factory=list)
    """可能隔开正文和脚注的短横线"""


def read_sheets(file: PdfDocument, watermarks: Watermarks) -> list[Sheet]:
    sheets = [Sheet() for _ in range(len(file))]
    for i in chain(range(len(file)), watermarks.missed()):  # 看到后面才认出水印的页, 最后重读一遍
        page = read_visible(file, i)
        watermarks.lift(page, i + 1)
        sheets[i] = Sheet(page.width, read_items(page, i + 1), read_separators(page))
    return sheets


def read_visible(file: PdfDocument, i: int) -> Page:
    """坏掉的页打开时是空白, 当成认不出的图"""

    try:
        page = read_page(open_page(file, i))
    except PdfiumError:
        return Page(0, [], [], [], [], [], has_drawings=True)
    hide_garbled(page)
    return page
