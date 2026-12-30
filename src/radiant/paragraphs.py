from itertools import groupby

from radiant.layout import SENTENCE_END, Column, Layout, Layouts, column
from radiant.lines import Line
from radiant.tables import Item, Table

TIGHT = 1.7
"""标题排成几行时, 行距不到字号的这么多倍。封面上各写各的几行离得更远"""


def join(pages: list[list[Item]], layouts: Layouts) -> list[list[Line] | Table]:
    """把被排版断开的行接回成一段, 跨页的也接, 算在开头那一页"""

    paragraphs: list[list[Line] | Table] = []
    latest: dict[Column, list[Line]] = {}
    """每一栏里最近的一段"""
    for page in pages:
        for i, line in enumerate(page):
            if isinstance(line, Table):
                paragraphs.append(line)
                continue
            paragraph = latest.get(column(line))
            if paragraph and _is_next(paragraph[-1], line, i == 0) and _continues(paragraph, line, layouts[paragraph[-1]]):
                paragraph.append(line)
                continue
            paragraph = [line]
            paragraphs.append(paragraph)
            if not line.is_alone:
                latest[column(line)] = paragraph
    return paragraphs


def join_cell(items: list[Item], layouts: Layouts) -> list[list[Line] | Table]:
    """一格里的各段。窄格里常常看不出写没写满, 所以话没说完就接上, 词被切开比多接一行更糟"""

    pages = [list(page) for _, page in groupby(items, key=lambda item: item.page)]
    paragraphs: list[list[Line] | Table] = []
    for paragraph in join(pages, layouts):
        above = paragraphs[-1] if paragraphs else None
        if isinstance(above, list) and isinstance(paragraph, list) and _is_unfinished(above[-1], paragraph[0]):
            above += paragraph
        else:
            paragraphs.append(paragraph)
    return paragraphs


def _is_unfinished(last: Line, line: Line) -> bool:
    """格里的话没说完: 没有句号, 下一行没有编号, 剩下的地方也不宽裕"""

    if last.is_alone or line.is_alone or line.is_labeled or last.text[-1] in SENTENCE_END or not last.cell:
        return False
    is_full = last.cell.width - last.width < line.first_word + 2 * last.style.size  # 两边各留一个字
    return is_full or len(last.text) == 1  # 竖着写的一行只有一个字


def _is_next(last: Line, line: Line, starts_page: bool) -> bool:
    """两行在同一格里或者正好跨页, 字一样大, 又不是表格或目录的一行"""

    is_beside = last.cell == line.cell if last.page == line.page else starts_page
    is_row = line.is_alone or last.is_contents or not line.cell and last.gaps + line.gaps > 1
    return is_beside and not is_row and abs(last.style.size - line.style.size) < 1


def _continues(paragraph: list[Line], line: Line, layout: Layout) -> bool:
    """这一行是不是接着上一段

    换行只有一个原因: 剩下的地方放不下下一个词。换行后从哪里开始也是固定的, 另起的一段则会缩进或者有编号
    """

    first, last = paragraph[0], paragraph[-1]
    size = last.style.size

    def starts_at(x: float) -> bool:
        return abs(line.left - x) < size / 2

    # 上一段首行缩进, 话没说完, 这一行又顶格, 差一两个字写满也是接着的, 行首的编号也只是碰巧
    is_wrapped = starts_at(layout.left) and first.left > line.left + size / 2 and last.text[-1] not in SENTENCE_END
    if line.is_labeled and not is_wrapped:
        return False
    if last.page == line.page and _is_same_title(last, line):
        return True

    room = layout.right - last.right - (size * 2 if is_wrapped else 0)
    if room > line.first_word or last.page == line.page and last.middle - line.middle > layout.pitch * 1.2:
        return False
    if len(paragraph) > 1:
        return starts_at(last.left)
    return starts_at(layout.left) or first.is_labeled and starts_at(first.hanging)


def _is_same_title(last: Line, line: Line) -> bool:
    """居中的标题排成几行: 样子相同, 紧挨着, 中线对齐而左边不齐"""

    size = last.style.size
    is_centered = abs(last.left + last.right - line.left - line.right) < size and abs(last.left - line.left) > 2
    return is_centered and last.style == line.style and 0 < last.middle - line.middle < size * TIGHT
