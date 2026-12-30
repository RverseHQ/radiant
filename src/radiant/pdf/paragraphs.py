from radiant.pdf.layout import Column, Layouts, column
from radiant.pdf.lines import Line
from radiant.pdf.tables import Item, Table

TIGHT = 1.7
"""标题排成几行时, 行距不到字号的这么多倍。封面上各写各的几行离得更远"""


def join(items: list[Item], layouts: Layouts) -> list[list[Line] | Table]:
    """把被排版断开的行接回成一段, 跨页的也接, 算在开头那一页"""

    paragraphs: list[list[Line] | Table] = []
    latest: dict[Column, list[Line]] = {}
    """每一栏里最近的一段"""
    for i, line in enumerate(items):
        if isinstance(line, Table):
            paragraphs.append(line)
            continue
        paragraph = latest.get(column(line))
        starts_page = items[i - 1].page != line.page
        if paragraph and _continues(paragraph, line, starts_page, layouts):
            paragraph.append(line)
            continue
        paragraph = [line]
        paragraphs.append(paragraph)
        if not line.is_alone:
            latest[column(line)] = paragraph
    return paragraphs


def _continues(paragraph: list[Line], line: Line, starts_page: bool, layouts: Layouts) -> bool:
    """这一行是不是接着上一段

    换行只有一个原因: 剩下的地方放不下下一个词。剩多少有两种看法
    - 看边框: 同一格里, 话没说完, 两边剩下的又不宽裕, 就是接着的。窄格里没几行字, 只能这么看
    - 看版式: 别的行写到哪里, 换行后从哪里开始。整页的正文和格里的长文都这么看
    """

    first, last = paragraph[0], paragraph[-1]
    size = last.style.size
    if line.is_alone:
        return False

    if last.cell and last.cell == line.cell and last.is_unfinished and not line.is_labeled:
        spare = last.cell.width - last.width - 2 * size  # 两边各留一个字
        if spare < line.first_word or len(last.text) == 1:  # 竖着写的一行只有一个字
            return True

    is_beside = last.cell == line.cell if last.page == line.page else starts_page
    is_row = last.is_contents or not line.cell and last.gaps + line.gaps > 1  # 目录和没画线的表格
    if not is_beside or is_row or abs(size - line.style.size) >= 1:
        return False

    def starts_at(x: float) -> bool:
        return abs(line.left - x) < size / 2

    layout = layouts[last]
    # 上一段首行缩进, 话没说完, 这一行又顶格, 差一两个字写满也是接着的, 行首的编号也只是碰巧
    is_wrapped = starts_at(layout.left) and first.left > line.left + size / 2 and last.is_unfinished
    if line.is_labeled and not is_wrapped:
        return False
    if _is_same_title(last, line):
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
