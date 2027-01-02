import re
from collections import Counter
from dataclasses import dataclass, replace
from itertools import pairwise
from statistics import median_low

from radiant.docx.powers import SUPERSCRIPTS
from radiant.pdf.columns import Area, read_blocks, read_columns
from radiant.pdf.grid import Cell
from radiant.pdf.page import UNKNOWN, Box, Character, Picture, Style, is_wide

OPENING = "（《“‘【〔「『［([<"
"""不能放在行尾的标点"""

ENDING = "）》”’】〕」』］)]>"
"""和上面的一一对应"""

CLOSING = "，。、；：？！,.;:?!%" + ENDING
"""不能放在行首的标点"""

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

UNREADABLE = re.compile(f"{UNKNOWN}[{UNKNOWN} ]*{UNKNOWN}")
"""一串认不出的字"""

BOLD_SHIFT = 0.12
"""字体没有粗体时把字错开这么多再画一遍, 单位是字"""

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
    inked = [sorted((c for string in row for c in string if not c.text.isspace()), key=lambda c: c.left) for row in rows]
    columns = read_columns(inked)
    if not cell:
        columns += read_blocks([row for row in inked if not column_at(columns, row[0])])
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


def read_rows(characters: list[Character]) -> list[list[list[Character]]]:
    """把高低差不多的几串字归成一行"""

    rows: list[list[list[Character]]] = []
    bases: list[Character] = []
    """每行最大的字, 上标下标和它比高低"""
    for string in sorted(_strings(characters), key=lambda string: -_base(string).middle):
        base = _base(string)
        if rows and _is_level(bases[-1], base):
            rows[-1].append(string)
            bases[-1] = max(bases[-1], base, key=lambda c: c.style.size)
        else:
            rows.append([string])
            bases.append(base)
    return [row for row in rows if any(not c.text.isspace() for string in row for c in string)]


def _strings(characters: list[Character]) -> list[list[Character]]:
    """一个紧挨着一个画的字。上标下标大小不同, 高低也不同, 挨着谁就和谁在一行"""

    strings: list[list[Character]] = []
    last = None
    for c in characters:
        if last and _is_beside(last, c):
            strings[-1].append(c)
        else:
            strings.append([c])
        last = c
    return strings


def _is_beside(last: Character, c: Character) -> bool:
    gap, size = abs(c.left - last.right), max(c.style.size, last.style.size)
    if c.style.size == last.style.size:
        return gap < size * 0.1 and c.bottom == last.bottom
    return gap < size * 0.3 and c.bottom < last.top and c.top > last.bottom


def _base(string: list[Character]) -> Character:
    """最大的字, 一样大的是第一个"""

    return max(string, key=lambda c: c.style.size)


def _is_level(some: Character, other: Character) -> bool:
    """各自的正中都在对方的上下之间"""

    return some.bottom < other.middle < some.top and other.bottom < some.middle < other.top


def _visible(strings: list[list[Character]]) -> list[Character]:
    """从左到右排好, 去掉空白和为了加粗错开一点重复画的字, 看得出的空格补在后一个字前面"""

    visible: list[Character] = []
    spaced: set[int] = set()
    """前面画了空格的字"""
    drawn: dict[str, list[Character]] = {}
    for c in (c for string in sorted(strings, key=_start) for c in string):
        if c.text.isspace():
            spaced.add(len(visible))
        elif not any(_is_again(c, other) for other in drawn.setdefault(c.text, [])):
            drawn[c.text].append(c)
            visible.append(c)

    wide = [is_wide(c.text[-1]) for c in visible]
    gaps = [(b.left - a.right, x + y) for (a, b), (x, y) in zip(pairwise(visible), pairwise(wide), strict=True)]
    """相邻两个字的距离, 和其中有几个是中文"""
    # 两端对齐和分散对齐会把整行的字一起拉开, 那不是空格
    usual_wide = _usual([gap for gap, count in gaps if count == 2])
    usual_narrow = _usual([gap for i, (gap, count) in enumerate(gaps, 1) if count == 0 and i not in spaced])
    for i, (gap, count) in enumerate(gaps, 1):
        is_drawn = i in spaced
        # 标点自己就占着一块空白, 空着的括号除外
        if not is_drawn and (visible[i - 1].text[-1] in OPENING) != (visible[i].text in CLOSING):
            continue
        # 没有画空格的, 离得远了看上去也有空格。中文和西文之间本来就会空出四分之一到半个字
        least, usual = ((0.15, usual_narrow), (0.6, 0), (0.4, usual_wide))[count]
        if gap > usual + visible[i].style.size * (0.1 if is_drawn else least):
            visible[i] = replace(visible[i], text=" " + visible[i].text)
    return _raise_powers(visible)


def _start(string: list[Character]) -> float:
    """从哪里开始。“《”的左半边是空白, 前面的字可以叠进去"""

    first = string[0]
    return first.left + first.width / 2 * (first.text in OPENING and first.width > first.style.size / 2)


def _is_again(c: Character, other: Character) -> bool:
    """同一个字重复画, 最多错开十分之一个字, 挨着写的两个一样的字至少隔五分之一"""

    near = c.style.size * BOLD_SHIFT
    return abs(c.left - other.left) < near and abs(c.bottom - other.bottom) < near / 2


def _usual(gaps: list[float]) -> float:
    return max(median_low(gaps), 0) if gaps else 0


def _raise_powers(row: list[Character]) -> list[Character]:
    """紧跟在数字后面的上标写成 Unicode 的上标, 照样写成平常的字就成了另一个数: 10⁵ 和 105"""

    raised = []
    base = row[0]
    for c in row:
        is_small = c.style.size < base.style.size * 0.8 and c.bottom > base.bottom + base.style.size * 0.2
        if is_small and base.text[-1].isdigit() and ord(c.text[0]) in SUPERSCRIPTS:
            c = replace(c, text=c.text.translate(SUPERSCRIPTS))
        else:
            base = c
        raised.append(c)
    return raised


def _line(strings: list[list[Character]], number: int, cell: Cell | None, area: Area | None) -> Line:
    row = _visible(strings)
    text = UNREADABLE.sub(UNKNOWN, "".join(c.text for c in row)).strip()
    styles = Counter(c.style for c in row if is_wide(c.text[-1])) or Counter(c.style for c in row)
    return Line(
        left=row[0].left,
        bottom=min(c.bottom for c in row),
        right=row[-1].right,
        top=max(c.top for c in row),
        page=number,
        text=text,
        style=styles.most_common(1)[0][0],
        ends_in_space=WORDS.search(text) is not None
        or any(c.text.isspace() and c.left > row[-1].left for string in strings for c in string),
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
