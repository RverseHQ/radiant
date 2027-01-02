from dataclasses import dataclass

from radiant.pdf.glyphs import is_wide
from radiant.pdf.layout import EVEN, INDENT, Layout, Layouts
from radiant.pdf.lines import Line
from radiant.pdf.rows import ENDING, OPENING
from radiant.pdf.tables import Item, Table

APART = 3.5
"""一段里的两行最多隔这么多个字"""


@dataclass(slots=True, eq=False)
class Paragraph:
    """一段, 跨页的算在开头那一页"""

    lines: list[Line]
    level: int = 0
    """几级标题, 0 是正文"""

    @property
    def page(self) -> int:
        return self.lines[0].page

    @property
    def text(self) -> str:
        return "".join(line.text for line in self.lines)


type Block = Paragraph | Table


def join(items: list[Item], layouts: Layouts) -> list[Block]:
    """把被排版断开的行接回成一段"""

    blocks: list[Block] = []
    latest: dict[tuple[int, int] | None, Paragraph] = {}
    """表格的每一列里最近的一段, 列用左右边框表示, 不在表格里是 None"""
    for i, item in enumerate(items):
        if isinstance(item, Table):
            blocks.append(item)
            continue
        column = (round(item.cell.left), round(item.cell.right)) if item.cell else None
        paragraph = latest.get(column)
        starts_page = items[i - 1].page != item.page and not isinstance(items[i - 1], Table)
        if paragraph and continues(paragraph, item, starts_page, layouts):
            paragraph.lines.append(item)
            continue
        paragraph = Paragraph([item])
        blocks.append(paragraph)
        if not item.is_alone:
            latest[column] = paragraph
    return blocks


def continues(paragraph: Paragraph, line: Line, starts_page: bool, layouts: Layouts) -> bool:
    """这一行是不是接着上一段。换行只有一个原因: 剩下的地方放不下下一个词。放得下还换了行, 就是分段"""

    last = paragraph.lines[-1]
    is_beside = last.cell is line.cell if last.page == line.page else starts_page
    if line.is_alone or not is_beside or is_row(last, line):
        return False
    if is_quoting(last.text, line.text) or is_upright(last) and is_upright(line):
        return True
    shift = layouts[line].left - layouts[last].left if line.area is not last.area else 0  # 接到另一栏的顶上
    return not layouts[last].fits(last, line) and goes_on(paragraph, line, line.left - shift, layouts[last])


def goes_on(paragraph: Paragraph, line: Line, left: float, layout: Layout) -> bool:
    """放不下也可能是段尾碰巧写满了, 所以还要看下一行: 样子变没变, 从哪里开始, 有没有编号"""

    first, last = paragraph.lines[0], paragraph.lines[-1]
    size = last.style.size

    def starts_at(x: float) -> bool:
        return abs(left - x) < size / 2

    distance = last.middle - line.middle if last.page == line.page else 0
    if distance > APART * size or abs(size - line.style.size) >= 1:
        return False
    if left < first.left - size / 2:  # 段首缩进了, 顶格的“甲方承诺：”只是碰巧
        return last.is_unfinished or not line.is_numbered
    if first is not last and starts_at(last.left):
        return last.is_unfinished or not line.is_labeled
    if line.is_labeled or not last.is_unfinished:
        return False

    # 只有一行, 还看不出后面的行从哪里开始
    is_centered = abs(last.center - line.center) < EVEN
    is_hanging = first.is_labeled and starts_at(first.hanging)
    is_flush = starts_at(first.left) and first.left <= layout.left + size
    is_full = abs(layout.room(last)) < EVEN and left < first.left + INDENT * size  # 正好写到边上, 碰巧的可能很小
    return is_centered or is_hanging or is_flush or is_full


def is_quoting(above: str, below: str) -> bool:
    """括号或书名号在上一行打开, 到下一行才合上, 话一定没说完"""

    return any(
        above.rfind(mark) > above.rfind(end) and end in below.partition(mark)[0]
        for mark, end in zip(OPENING, ENDING, strict=True)
    )


def is_upright(line: Line) -> bool:
    """竖着写的, 一行只有一个汉字"""

    return len(line.text) == 1 and is_wide(line.text)


def is_row(last: Line, line: Line) -> bool:
    """目录和没画线的表格, 本来就是一行一行的"""

    return last.is_contents or any(abs(a - b) < last.style.size / 2 for a in last.stops for b in line.stops)
