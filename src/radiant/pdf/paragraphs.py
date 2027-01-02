from radiant.pdf.glyphs import is_wide
from radiant.pdf.layout import EVEN, INDENT, Layout, Layouts
from radiant.pdf.lines import Line
from radiant.pdf.rows import ENDING, OPENING
from radiant.pdf.tables import Item, Table

FAR = 3.5
"""一段里的两行最多隔这么多个字"""

type Column = tuple[int, int] | None
"""表格里的一栏, 用左右边框表示, 不在表格里是 None"""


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
    """这一行是不是接着上一段. 换行只有一个原因: 剩下的地方放不下下一个词. 放得下还换了行, 就是分段"""

    last = paragraph[-1]
    is_beside = last.cell == line.cell if last.page == line.page else starts_page
    if line.is_alone or not is_beside or _is_row(last, line):
        return False
    if _is_quoting(last.text, line.text) or _is_upright(last) and _is_upright(line):
        return True
    shift = layouts[line].left - layouts[last].left if line.area is not last.area else 0  # 接到另一栏的顶上
    return not layouts[last].fits(last, line) and _goes_on(paragraph, line, line.left - shift, layouts[last])


def _goes_on(paragraph: list[Line], line: Line, left: float, layout: Layout) -> bool:
    """放不下也可能是段尾碰巧写满了, 所以还要看下一行: 样子变没变, 从哪里开始, 有没有编号"""

    first, last = paragraph[0], paragraph[-1]
    size = last.style.size

    def starts_at(x: float) -> bool:
        return abs(left - x) < size / 2

    is_full = abs(layout.room(last, line)) < EVEN and last.is_unfinished
    """两端对齐的行正好写到边上, 话又没说完, 碰巧的可能很小"""
    distance = last.middle - line.middle if last.page == line.page else 0
    if distance > FAR * size or abs(size - line.style.size) >= 1 and not is_full:
        return False
    if left < first.left - size / 2:  # 段首缩进了, 顶格的“甲方承诺：”只是碰巧
        return last.is_unfinished or not line.is_numbered
    if len(paragraph) > 1 and starts_at(last.left):
        return last.is_unfinished or not line.is_labeled
    if line.is_labeled or not last.is_unfinished:
        return False
    is_centered = abs(last.left + last.right - line.left - line.right) < 2 * EVEN
    is_hanging = first.is_labeled and starts_at(first.hanging)
    is_indented = first.left > layout.left + size
    return (
        is_centered or is_hanging or starts_at(first.left) and not is_indented or is_full and left < first.left + INDENT * size
    )


def column(line: Line) -> Column:
    """一行字所在的栏"""

    return (round(line.cell.left), round(line.cell.right)) if line.cell else None


def _is_quoting(above: str, below: str) -> bool:
    """括号或书名号在上一行打开, 到下一行才合上, 话一定没说完"""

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
