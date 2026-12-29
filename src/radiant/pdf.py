import re

import pypdfium2.raw as pdfium
from pypdfium2 import PdfDocument, PdfiumError

from radiant.headings import Headings
from radiant.layout import Layouts
from radiant.lines import LEADER, Line, is_wide, read_lines, read_tilted
from radiant.margins import Margins
from radiant.markdown import IMAGE, escape_start, inline
from radiant.package import ReadError
from radiant.page import read_page
from radiant.paragraphs import join

BULLET = re.compile(rf"^[•●⚫◆■▪➢❖·{IMAGE}]\s*(?=[^{IMAGE}])")
"""项目符号, 认不出的图形在开头也是"""


def read(data: bytes) -> str:
    """把 PDF 读成 Markdown, 内容和人打开时看到的一致

    读不了就抛 ReadError
    """

    lines, tilted = [], []
    try:
        for number, sheet in enumerate(PdfDocument(data), 1):
            page = read_page(sheet)
            lines.append(read_lines(page, number))
            tilted.append(read_tilted(page, number))
    except PdfiumError as e:
        raise ReadError("文件有密码" if e.err_code == pdfium.FPDF_ERR_PASSWORD else f"文件损坏: {e}") from e

    margins = Margins(lines)
    parts = [margins.split(page) for page in lines]
    bodies = [body for _, body, _ in parts]
    layouts = Layouts(bodies)
    paragraphs = join(bodies, layouts)
    headings = Headings(paragraphs, layouts)

    pages: list[list[str]] = [[] for _ in bodies]
    for paragraph in paragraphs:
        pages[paragraph[0].page - 1].append(headings.mark(paragraph) + _write(paragraph))

    document = []
    for number, (header, _, footer) in enumerate(parts, 1):
        footer += margins.unwritten(tilted[number - 1])
        document += [f"<!-- 第 {number} 页 -->", *map(_write_line, header), *pages[number - 1], *map(_write_line, footer)]
    return "\n\n".join(document) + "\n"


def _write_line(line: Line) -> str:
    return _write([line])


def _write(paragraph: list[Line]) -> str:
    """一段写成一行"""

    text = paragraph[0].text
    for line in paragraph[1:]:
        # 西文在空格处换行, 接回来要补上
        text += line.text if is_wide(text[-1]) or is_wide(line.text[0]) or text[-1] == "-" else " " + line.text
    text = text.encode("utf-16", "surrogatepass").decode("utf-16", "replace")  # 表情是分成两半读出来的
    text = LEADER.sub("\t", text)
    if BULLET.match(text):
        return "- " + inline(BULLET.sub("", text))
    return escape_start(inline(text))
