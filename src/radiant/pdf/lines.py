import re
from collections import Counter
from dataclasses import dataclass
from itertools import pairwise

from radiant.pdf.columns import Area, read_columns
from radiant.pdf.glyphs import UNKNOWN, is_wide
from radiant.pdf.grid import Cell
from radiant.pdf.page import Box, Character, Picture, Style
from radiant.pdf.rows import CLOSING, OPENING, read_rows, visible

NUMBER = (
    r"[（(]?\d{1,3}([)）、]|[.．](?!\d))|[（(]?[a-zA-Z][)）]|\d{1,2}([.．]\d{1,2})+|[（(]?[一二三四五六七八九十]+[)）、]"
    r"|第[\d一二三四五六七八九十百]+[章节条]|附件\d*|[①-⒇•●⚫◆■▪➢❖·√-]"
)
"""段落开头的编号"""

LABEL = re.compile(rf"({NUMBER}|(?!\d+[:：]\d|\w+://)\w{{2,8}}[:：](?=.))+")
"""编号, 或者“附件：”“抄送：”, 时间和网址里的冒号不算"""

PAGE_NUMBER = re.compile(
    r"D(\d{1,4}|[ivx]+)D|D第?\s*\d+\s*(页|/)[\s，,/]*(共?\s*\d+\s*页?)?D|D共\s*\d+\s*页[\s，,/]*第\s*\d+\s*页D"
    r"|Dpage\s*\d+(\s*(of|/)\s*\d+)?D".replace("D", r"[\s\-—–－―·•.|︱]*"),
    re.IGNORECASE,
)
"""印在纸上的页码"""

LEADER = re.compile(r"\s*[.．…·]{6,}\s*")
"""目录里标题和页码之间的点"""

LEFTWARD = r"\u0590-\u08ff\ufb1d-\ufdff\ufe70-\ufefc"
"""希伯来文和阿拉伯文这些从右往左写的字"""

FACING = str.maketrans("()[]{}<>«»", ")(][}{><»«")
"""左右相对的括号"""

UNREADABLE = re.compile(f"{UNKNOWN}[{UNKNOWN} ]*{UNKNOWN}")
"""一串认不出的字"""

WIDE = r"\u2e80-\uffef"
WORDS = re.compile(rf"[^\W\d_{WIDE}][,.;:]? [^\W\d_{WIDE}]|[\s{WIDE}][^\s{WIDE}]*[^\W_{WIDE}][,.;:]?$")
"""看得出换行处是空格的行: 一个个西文词, 或者最后一个词或数前面还有别的字, 不是长得占满一行才断开的"""

SENTENCE_END = "。！？"
"""一句话的结尾"""


@dataclass(slots=True)
class Line(Box):
    """看上去在同一行的字"""

    page: int
    text: str
    style: Style
    """大多数字的样子"""
    ends_in_space: bool
    """换行处有一个空格。有的软件不画, 但西文句子总是在空格处换行, 只有一行放不下的长词才从中间断开"""
    first_word: float
    """第一个词的宽度, 上一行剩下的地方不够放才会换行"""
    hanging: float
    """编号后面第一个字的位置, 没有编号就是第一个字的位置"""
    columns: list[float]
    """空了一个字以上再接着写的地方, 没画线的表格上下几行会对齐"""
    cell: Cell | None
    """在表格的哪一格里"""
    area: Area | None
    """在分栏的哪一栏里"""
    is_alone: bool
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

    @property
    def is_page_number(self) -> bool:
        """印在纸上的页码"""

        return PAGE_NUMBER.fullmatch(self.text) is not None


def read_lines(characters: list[Character], number: int, cell: Cell | None = None) -> list[Line]:
    """第几页的一处地方从上到下的各行, 分栏的一栏一栏读"""

    rows = read_rows(characters)
    inked = [sorted((c for c in row if not c.text.isspace()), key=lambda c: c.left) for row in rows]
    columns = read_columns(inked)
    if not columns:
        return [_line(row, number, cell, None) for row in rows]

    parts: dict[Area | None, list[Character]] = {}
    for c in characters:
        parts.setdefault(column_at(columns, c), []).append(c)
    return [_line(row, number, cell, area) for area, part in parts.items() for row in read_rows(part)]


def column_at(columns: list[Area], box: Box) -> Area | None:
    """正中落在哪一栏里"""

    x = (box.left + box.right) / 2
    return next((c for c in columns if c.left <= x <= c.right and c.bottom <= box.middle <= c.top), None)


def alone(text: str, box: Box, number: int) -> Line:
    """不是一行字, 但也占一行, 按上边缘排在字中间"""

    content, artifact = (box.content, box.artifact) if isinstance(box, Picture) else (0, False)
    style = Style(0, "", False, 0, False, artifact=artifact)
    return Line(box.left, box.top, box.right, box.top, number, text, style, False, 0, 0, [], None, None, True, content)


def _read_backwards(text: str) -> str:
    """从右往左写的字倒过来才是读的顺序, 括号也跟着换方向, 夹着的数字和西文还是从左往右"""

    backwards = len(re.findall(f"[{LEFTWARD}]", text))
    if not backwards:
        return text
    if backwards * 2 <= sum(map(str.isalpha, text)):  # 西文里夹着几个词
        return re.sub(rf"[{LEFTWARD}](?:[\s{LEFTWARD}]*[{LEFTWARD}])?", _flip, text)
    return re.sub(rf"[^\W{LEFTWARD}](?:[^{LEFTWARD}]*[^\W{LEFTWARD}])?", _flip, text[::-1].translate(FACING))


def _flip(run: re.Match[str]) -> str:
    return run[0][::-1].translate(FACING)


def _line(drawn: list[Character], number: int, cell: Cell | None, area: Area | None) -> Line:
    row = visible(drawn)
    text = _read_backwards(UNREADABLE.sub(UNKNOWN, "".join(c.text for c in row)).strip())
    styles = Counter(c.style for c in row if is_wide(c.text[-1])) or Counter(c.style for c in row)
    return Line(
        left=row[0].left,
        bottom=min(c.bottom for c in row),
        right=row[-1].right,
        top=max(c.top for c in row),
        page=number,
        text=text,
        style=styles.most_common(1)[0][0],
        ends_in_space=WORDS.search(text) is not None or any(c.text.isspace() and c.left > row[-1].left for c in drawn),
        first_word=_first_word(row),
        hanging=_hanging(row),
        columns=[after.left for before, after in pairwise(row) if after.left - before.right > after.style.size],
        cell=cell,
        area=area,
        is_alone=False,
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
