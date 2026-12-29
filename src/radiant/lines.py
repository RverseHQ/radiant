import re
from collections import Counter
from dataclasses import dataclass, replace
from itertools import pairwise
from statistics import median

from radiant.cells import Cell, Grid
from radiant.markdown import IMAGE
from radiant.page import Box, Character, Page, Style
from radiant.pictures import is_garbled, visible_pictures

OPENING = "（《“‘【〔「『([<"
"""不能放在行尾的标点"""

CLOSING = "，。、；：？！）》”’】〕」』,.;:?!)]>%"
"""不能放在行首的标点"""

LABEL = re.compile(
    r"([（(]?\d{1,2}[)）、.．](?!\d)|\d{1,2}([.．]\d{1,2})+|[（(]?[一二三四五六七八九十]+[)）、]"
    r"|第[\d一二三四五六七八九十百]+[章节条]|附件\d*|\w{2,8}[:：](?=.)|[①-⑳•●⚫◆■▪➢❖·√-])+"
)
"""段落开头的编号和“附件：”“抄送：”"""

PAGE_NUMBER = re.compile(r"[^\w%]*(\d{1,4}|[ivxIVX]+)[^\w%]*|\W*第?\s*\d+\s*(页|/)\W*(共?\s*\d+\s*页?)?\W*")
"""印在纸上的页码"""

LEADER = re.compile(r"\s*[.．…·]{6,}\s*")
"""目录里标题和页码之间的点"""

REPEATED = re.compile(r"^(.+?)( \1)+$")
"""同样的字写了几遍"""


@dataclass(slots=True)
class Line(Box):
    """看上去在同一行的字"""

    page: int
    text: str
    style: Style
    """大多数字的样子"""
    first_word: float
    """第一个词的宽度, 上一行剩下的地方不够放才会换行"""
    hanging: float
    """编号后面第一个字的位置, 没有编号就是第一个字的位置"""
    gaps: int
    """空了一个字以上的地方有几处, 没画线的表格会有好几处"""
    cell: Cell | None
    """在表格的哪一格里"""
    is_alone: bool
    """不和前后相接: 图片, 横跨几格的行"""

    @property
    def is_labeled(self) -> bool:
        """开头有编号"""

        return self.hanging > self.left

    @property
    def is_contents(self) -> bool:
        """目录的一行"""

        return LEADER.search(self.text) is not None

    @property
    def is_page_number(self) -> bool:
        """印在纸上的页码"""

        return PAGE_NUMBER.fullmatch(self.text) is not None


def read_lines(page: Page, number: int) -> list[Line]:
    """从上到下的各行, 图片也是一行, 只有图和认不出字的页是一张图片"""

    is_unreadable = is_garbled(page)
    lines = [] if is_unreadable else _text_lines(page, number)
    lines += [_picture(box, number) for box in visible_pictures(page)]
    if (page.has_drawings or is_unreadable) and all(line.is_page_number for line in lines):
        lines.append(_picture(Box(0, 0, 0, 0), number))
    return sorted(lines, key=lambda line: -line.middle)


def read_tilted(page: Page, number: int) -> list[Line]:
    """斜着和竖着的字, 多半是水印, 一行里重复几遍的只留一遍"""

    lines = [_line([(None, row)], number) for row in _rows(page.tilted)]
    return [replace(line, text=REPEATED.sub(r"\1", line.text)) for line in lines]


def _picture(box: Box, number: int) -> Line:
    """图片按上边缘排在字中间"""

    style = Style(0, "", False, 0, False)
    return Line(box.left, box.top, box.right, box.top, number, IMAGE, style, 0, 0, 0, None, True)


def _text_lines(page: Page, number: int) -> list[Line]:
    grid = Grid(page.rules)
    lines = []
    last = None
    for row in _rows(page.characters):
        pieces = grid.split(row)
        same = [piece for piece in pieces if piece[0] == last]
        beside = [piece for piece in pieces if piece[0] != last]
        if last and same and beside:  # 旁边居中的格不打断这一格里的字
            lines.append(_line(beside, number))
            pieces = same
        lines.append(_line(pieces, number))
        last = lines[-1].cell
    return lines


def _rows(characters: list[Character]) -> list[list[Character]]:
    """把高低差不多的字归成一行"""

    rows: list[list[Character]] = []
    for character in sorted(characters, key=lambda c: -c.middle):
        if rows and rows[-1][0].bottom < character.middle < rows[-1][0].top:
            rows[-1].append(character)
        else:
            rows.append([character])
    return [_visible(row) for row in rows if any(not c.text.isspace() for c in row)]


def _visible(row: list[Character]) -> list[Character]:
    """从左到右排好, 去掉空白和为了加粗错开一点重复画的字, 看得出的空格补在后一个字前面"""

    visible: list[Character] = []
    spaced: set[int] = set()
    """前面有空白的字"""
    for character in sorted(row, key=lambda c: c.left):
        last = visible[-1] if visible else None
        if character.text.isspace():
            spaced.add(len(visible))
        elif not last or character.text != last.text or character.left - last.left > character.width / 2:
            visible.append(character)

    gaps = [after.left - before.right for before, after in pairwise(visible)]
    usual = max(median(gaps), 0) if gaps else 0  # 两端对齐会把整行的字一起拉开, 那不是空格
    for i, gap in enumerate(gaps, 1):
        if gap > usual + _space(visible[i - 1], visible[i], i in spaced):
            visible[i] = replace(visible[i], text=" " + visible[i].text)
    return visible


def _space(before: Character, after: Character, spaced: bool) -> float:
    """两个字离多远看上去有空格"""

    if spaced:
        return after.style.size * 0.1
    return after.style.size * (0.5 if is_wide(before.text[-1]) or is_wide(after.text) else 0.15)


def _line(pieces: list[tuple[Cell | None, list[Character]]], number: int) -> Line:
    """一行字, 分在几格里的用竖线隔开"""

    row = [character for _, piece in pieces for character in piece]
    styles = Counter(c.style for c in row if is_wide(c.text[-1])) or Counter(c.style for c in row)
    return Line(
        left=row[0].left,
        bottom=min(c.bottom for c in row),
        right=row[-1].right,
        top=max(c.top for c in row),
        page=number,
        text=" | ".join("".join(c.text for c in piece).strip() for _, piece in pieces),
        style=styles.most_common(1)[0][0],
        first_word=_first_word(row),
        hanging=_hanging(row),
        gaps=sum(after.left - before.right > after.style.size for before, after in pairwise(row)),
        cell=pieces[0][0] if len(pieces) == 1 else None,
        is_alone=len(pieces) > 1,
    )


def _first_word(row: list[Character]) -> float:
    """第一个词的宽度, 连同不能放在行尾和行首的标点"""

    end = 0
    while end < len(row) - 1 and row[end].text in OPENING:
        end += 1
    end += 1
    while end < len(row) and not is_wide(row[end - 1].text[-1]) and not is_wide(row[end].text[0]) and row[end].text[0] != " ":
        end += 1
    while end < len(row) and row[end].text in CLOSING:
        end += 1
    return row[end - 1].right - row[0].left


def _hanging(row: list[Character]) -> float:
    label = LABEL.match("".join(c.text[-1] for c in row))
    if not label:
        return row[0].left
    return row[label.end()].left if label.end() < len(row) else row[-1].right


def is_wide(text: str) -> bool:
    """中文和全角标点"""

    return "\u2e80" <= text <= "\uffef"
