from radiant.pdf.layout import EVEN, INDENT, Column, Layouts, column
from radiant.pdf.lines import ENDING, OPENING, Line, is_wide
from radiant.pdf.tables import Item, Table

FULL_WIDTH = str.maketrans("()[]", "（）［］")
"""全角和半角的括号常常混着配对"""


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
        starts_page = items[i - 1].page != line.page and not isinstance(items[i - 1], Table)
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

    换行只有一个原因: 剩下的地方放不下下一个词. 放得下还换了行, 就是分段. 放不下也可能是段尾碰巧写满了, 再看下一行从哪里开始
    """

    first, last = paragraph[0], paragraph[-1]
    is_beside = last.cell == line.cell if last.page == line.page else starts_page
    if line.is_alone or not is_beside or _is_row(last, line):
        return False
    if _is_quoting(last.text, line.text) or _is_upright(last) and _is_upright(line):
        return True

    layout = layouts[last]
    if layout.fits(last, line):
        return False

    size = last.style.size
    is_full = abs(layout.room(last, line)) < EVEN and last.is_unfinished
    """两端对齐的行正好写到边上, 话又没说完, 碰巧的可能很小"""
    distance = last.middle - line.middle if last.page == line.page else 0
    if distance > layout.pitch(size) * 1.8:
        return False

    def starts_at(x: float) -> bool:
        return abs(line.left - x) < size / 2

    is_resized = abs(size - line.style.size) >= 1
    is_outdented = line.left < first.left - size / 2
    if is_outdented or len(paragraph) > 1 and starts_at(last.left):
        is_labeled = line.is_numbered if is_outdented else line.is_labeled  # 段首缩进了, 顶格的“甲方承诺：”只是碰巧
        return last.is_unfinished and (is_full or not is_resized) or not is_labeled and not is_resized
    if line.is_labeled or is_resized or not last.is_unfinished:
        return False
    is_centered = abs(last.left + last.right - line.left - line.right) < 2 * EVEN
    return (
        starts_at(first.left) and (is_full or first.left < layout.left + size) or starts_at(first.hanging) or is_centered or is_full and line.left < first.left + INDENT * size
    )


def _is_quoting(above: str, below: str) -> bool:
    """括号或书名号在上一行打开, 到下一行才合上, 话一定没说完"""

    above, below = above.translate(FULL_WIDTH), below.translate(FULL_WIDTH)
    return any(
        above.rfind(mark) > above.rfind(end) and end in below.partition(mark)[0]
        for mark, end in zip(OPENING, ENDING, strict=True)
    )


def _is_upright(line: Line) -> bool:
    """竖着写的, 一行只有一个汉字"""

    return len(line.text) == 1 and is_wide(line.text)


def _is_row(last: Line, line: Line) -> bool:
    """目录和没画线的表格, 本来就是一行一行的"""

    return last.is_contents or any(abs(a - b) < last.style.size / 2 for a in last.columns for b in line.columns)
