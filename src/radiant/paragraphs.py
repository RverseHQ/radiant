from radiant.layout import EVEN, SENTENCE_END, Column, Layout, Layouts, column
from radiant.lines import Line

TIGHT = 1.7
"""标题排成几行时, 行距不到字号的这么多倍。封面上各写各的几行离得更远"""


def join(lines: list[Line], layouts: Layouts) -> list[list[Line]]:
    """把被排版断开的行接回成一段, 跨页的也接, 算在开头那一页"""

    paragraphs: list[list[Line]] = []
    latest: dict[Column, list[Line]] = {}
    """每一栏里最近的一段"""
    page = 0
    for line in lines:
        paragraph = latest.get(column(line))
        if (
            paragraph
            and _is_near(paragraph[-1], line, line.page != page)
            and _continues(paragraph, line, layouts[paragraph[-1]])
        ):
            paragraph.append(line)
        else:
            paragraphs.append([line])
            if not line.is_alone:
                latest[column(line)] = paragraphs[-1]
        page = line.page
    return paragraphs


def _is_near(last: Line, line: Line, starts_page: bool) -> bool:
    """两行是不是挨着, 一样大, 都不是表格的一行"""

    is_next = last.cell == line.cell if last.page == line.page else starts_page
    is_row = line.is_alone or last.gaps + line.gaps > 1 or "....." in last.text
    return is_next and not is_row and abs(last.style.size - line.style.size) < 1


def _continues(paragraph: list[Line], line: Line, layout: Layout) -> bool:
    """这一行是不是接着上一段: 上一行写满了, 这一行又从该另起的地方开始"""

    first, last = paragraph[0], paragraph[-1]
    size = last.style.size
    distance = last.middle - line.middle if last.page == line.page else 0
    room = layout.right - last.right
    if layout.is_centered(last) and abs(layout.offset(line)) < size:
        room *= 2  # 居中的行两边都有地方
    if layout.is_centered(line) and last.style == line.style and not line.is_labeled:
        return room < line.first_word - 1 or layout.is_centered(last) and distance < size * TIGHT

    def starts_at(x: float) -> bool:
        return abs(line.left - x) < size / 2

    # 首行缩进和悬挂缩进的段落, 第二行的位置就说明它是接着的
    is_wrapped = starts_at(layout.left) and first.left > line.left + size / 2
    is_hanging = starts_at(first.hanging) and first.is_labeled
    slack = -1.0
    if last.text[-1] in "、，":
        slack = layout.right  # 话没说完, 写没写满都是接着的
    elif last.text[-1] not in SENTENCE_END and not line.is_labeled and (is_wrapped or is_hanging):
        slack = size * 2
    if (
        room > line.first_word + slack
        or distance > (layout.pitch * 1.2 or size * 2)
        or line.is_labeled
        and (not is_wrapped or last.text[-1] in "。！？")
    ):
        return False
    if len(paragraph) > 1:
        return starts_at(last.left)
    if starts_at(last.left) and room < EVEN and last.text[-1] not in SENTENCE_END:
        return True
    return is_hanging or starts_at(layout.left) or line.left < last.left - size / 2
