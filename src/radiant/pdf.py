import re

from pypdfium2 import PdfDocument, PdfiumError

from radiant.headings import Headings
from radiant.layout import Layouts
from radiant.lines import Line, is_wide, read_lines, read_tilted
from radiant.margins import Margins
from radiant.markdown import IMAGE, escape_start, inline
from radiant.package import ReadError
from radiant.page import read_page
from radiant.paragraphs import join

LEADER = re.compile(r"\s*[.．…·]{6,}\s*")
"""目录里标题和页码之间的点"""

BULLET = re.compile(rf"^[•●⚫◆■▪➢❖·{IMAGE}]\s*(?=[^{IMAGE}])")
"""项目符号"""


def read(data: bytes) -> str:
    """把 PDF 读成 Markdown, 内容和人打开时看到的一致

    读不了就抛 ReadError
    """

    try:
        document = PdfDocument(data)
        pages = [read_page(page) for page in document]
    except PdfiumError as e:
        raise ReadError(f"文件损坏: {e}") from e

    lines = [read_lines(page, number) for number, page in enumerate(pages, 1)]
    tilted = [read_tilted(page, number) for number, page in enumerate(pages, 1)]
    margins = Margins(lines)
    parts = [margins.split(page) for page in lines]
    body = [line for _, page, _ in parts for line in page]
    layouts = Layouts([page for _, page, _ in parts])
    paragraphs = join(body, layouts)
    headings = Headings(paragraphs, layouts)

    out = []
    for number, (top, _, bottom) in enumerate(parts, 1):
        out.append(f"<!-- 第 {number} 页 -->")
        out += [write([line]) for line in top]
        for paragraph in paragraphs:
            if paragraph[0].page == number:
                out.append(headings.mark(paragraph) + write(paragraph))
        out += [write([line]) for line in bottom + margins.unwritten(tilted[number - 1])]
    return "\n\n".join(out) + "\n"


def write(paragraph: list[Line]) -> str:
    """一段写成一行"""

    text = paragraph[0].text
    for line in paragraph[1:]:
        text += line.text if is_wide(text[-1]) or is_wide(line.text[0]) or text[-1] == "-" else " " + line.text
    text = text.encode("utf-16", "surrogatepass").decode("utf-16", "replace")  # 表情等字是分成两半读出来的
    text = LEADER.sub("\t", text)
    if BULLET.match(text):
        return "- " + inline(BULLET.sub("", text))
    return escape_start(inline(text))
