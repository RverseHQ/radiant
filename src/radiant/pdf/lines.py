import re
from collections import Counter
from dataclasses import dataclass

from radiant.pdf.areas import Area, area_at, read_areas, trimmed
from radiant.pdf.box import Box
from radiant.pdf.characters import Character, Style
from radiant.pdf.glyphs import UNKNOWN, is_wide
from radiant.pdf.grid import Cell
from radiant.pdf.leftward import in_reading_order
from radiant.pdf.page import Picture
from radiant.pdf.rows import CLOSING, OPENING, Row, inked, read_rows, split_row, visible

NUMBER = (
    r"[（(]?\d{1,3}([)）、]|[.．](?!\d))|[（(]?[a-zA-Z][)）]|\d{1,2}([.．]\d{1,2})+|[（(]?[一二三四五六七八九十]+[)）、]"
    r"|第[\d一二三四五六七八九十百]+[章节条]|附件\d*|[①-⒇•●⚫◆■▪➢❖·√-]"
)
"""段落开头的编号"""

LABEL = re.compile(rf"({NUMBER}|(?!\d+[:：]\d|\w+://)\w{{2,8}}[:：](?=.))+")
"""编号, 或者“附件：”“抄送：”, 时间和网址里的冒号不算"""

LEADER = re.compile(r"\s*[.．…·]{6,}\s*")
"""目录里标题和页码之间的点"""

UNREADABLE = re.compile(f"{UNKNOWN}[{UNKNOWN} ]*{UNKNOWN}")
"""一串认不出的字"""

WIDE = r"\u2e80-\uffef"
WORDS = re.compile(rf"[^\W\d_{WIDE}][,.;:]? [^\W\d_{WIDE}]|[\s{WIDE}][^\s{WIDE}]*[^\W_{WIDE}][,.;:]?$")
"""看得出换行处是空格的行: 一个个西文词, 或者最后一个词或数前面还有别的字, 不是长得占满一行才断开的"""

SENTENCE_END = "。！？"
"""一句话的结尾"""


@dataclass(slots=True, eq=False)
class Line(Box):
    """看上去在同一行的字"""

    page: int
    text: str
    style: Style
    """大多数字的样子"""
    cell: Cell | None = None
    """在表格的哪一格里"""
    area: Area | None = None
    """在分栏的哪一栏里"""
    ends_in_space: bool = False
    """换行处有一个空格。有的软件不画, 但西文句子总是在空格处换行, 只有一行放不下的长词才从中间断开"""
    first_word: float = 0
    """第一个词的宽度, 上一行剩下的地方不够放才会换行"""
    hanging: float = 0
    """编号后面第一个字的位置, 没有编号就是第一个字的位置"""
    stops: tuple[float, ...] = ()
    """空了一个字以上再接着写的地方, 没画线的表格上下几行会对齐"""
    is_alone: bool = False
    """不和前后相接: 图片, 格里套着的表格的一行"""
    content: int = 0
    """是图片时在文件里占多少字节, 用来认出是不是同一张"""

    @property
    def is_labeled(self) -> bool:
        """开头有编号"""

        return self.hanging > self.left

    @property
    def is_numbered(self) -> bool:
        """开头是编号, 不是“甲方：”这样的词"""

        return re.match(NUMBER, self.text) is not None

    @property
    def is_unfinished(self) -> bool:
        """话没说完"""

        return self.text[-1] not in SENTENCE_END

    @property
    def is_contents(self) -> bool:
        """目录的一行"""

        return LEADER.search(self.text) is not None


def read_lines(characters: list[Character], page: int, cell: Cell | None = None) -> list[Line]:
    """第几页的一处地方从上到下的各行, 分栏的一栏一栏读"""

    rows = read_rows(characters)
    areas = read_areas([trimmed(inked(row)) for row in rows])
    if not areas:
        return [make_line(row, page, cell, None) for row in rows]

    parts: dict[Area | None, list[Character]] = {}
    for c in characters:
        parts.setdefault(area_at(areas, c), []).append(c)
    return [make_line(row, page, cell, area) for area, part in parts.items() for row in read_rows(part)]


def make_line(drawn: Row, page: int, cell: Cell | None, area: Area | None) -> Line:
    row = visible(drawn)
    text = in_reading_order(UNREADABLE.sub(UNKNOWN, "".join(c.text for c in row)).strip())
    styles = Counter(c.style for c in row if is_wide(c.text[-1])) or Counter(c.style for c in row)
    return Line(
        left=row[0].left,
        bottom=min(c.bottom for c in row),
        right=row[-1].right,
        top=max(c.top for c in row),
        page=page,
        text=text,
        style=styles.most_common(1)[0][0],
        cell=cell,
        area=area,
        ends_in_space=WORDS.search(text) is not None or any(c.text.isspace() and c.left > row[-1].left for c in drawn),
        first_word=first_word(row),
        hanging=hanging(row),
        stops=tuple(part[0].left for part in split_row(row, 1)[1:]),
    )


def alone(text: str, box: Box, page: int) -> Line:
    """不是一行字, 但也占一行, 按上边缘排在字中间"""

    content, artifact = (box.content, box.artifact) if isinstance(box, Picture) else (0, False)
    return Line(box.left, box.top, box.right, box.top, page, text, Style(artifact=artifact), is_alone=True, content=content)


def first_word(row: Row) -> float:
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


def hanging(row: Row) -> float:
    """编号后面第一个字的位置"""

    label = LABEL.match("".join(c.text[-1] for c in row))
    if not label:
        return row[0].left
    return row[label.end()].left if label.end() < len(row) else row[-1].right
