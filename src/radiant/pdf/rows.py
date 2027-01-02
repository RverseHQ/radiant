import math
from dataclasses import replace
from itertools import pairwise
from statistics import median_low

from radiant.docx.powers import SUPERSCRIPTS
from radiant.pdf.glyphs import is_wide
from radiant.pdf.page import Character

OPENING = "（《“‘【〔「『［([<"
"""不能放在行尾的标点"""

ENDING = "）》”’】〕」』］)]>"
"""和上面的一一对应"""

CLOSING = "，。、；：？！,.;:?!%" + ENDING
"""不能放在行首的标点"""

BOLD_SHIFT = 0.12
"""字体没有粗体时把字错开这么多再画一遍, 单位是字"""


def read_rows(characters: list[Character]) -> list[list[Character]]:
    """高低差不多的字归成一行, 行里从左到右, 画出来的空格也在"""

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
    ordered = [[c for string in sorted(row, key=_start) for c in string] for row in rows]
    return [row for row in ordered if any(not c.text.isspace() for c in row)]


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


def _start(string: list[Character]) -> float:
    """从哪里开始。“《”的左半边是空白, 前面的字可以叠进去"""

    first = string[0]
    return first.left + first.width / 2 * (first.text in OPENING and first.width > first.style.size / 2)


def visible(row: list[Character]) -> list[Character]:
    """看得见的字, 空格写在后一个字前面, 数字的上标写成 10⁵"""

    found: list[Character] = []
    spaced: set[int] = set()
    """前面画了空格的字"""
    drawn: dict[tuple[str, int], list[Character]] = {}
    """同样的字按左边分开放, 找重复画的时候只看附近"""
    for c in row:
        if c.text.isspace():
            spaced.add(len(found))
            continue
        place = round(c.left / _shift(c))
        if not any(_is_again(c, other) for x in (place - 1, place, place + 1) for other in drawn.get((c.text, x), ())):
            drawn.setdefault((c.text, place), []).append(c)
            found.append(c)
    return _raise_powers(_with_spaces(found, spaced))


def _shift(c: Character) -> float:
    """为了加粗再画一遍, 最多错开这么多。挨着写的两个一样的字至少隔五分之一个字"""

    return max(c.style.size, 1) * BOLD_SHIFT


def _is_again(c: Character, other: Character) -> bool:
    return abs(c.left - other.left) < _shift(c) and abs(c.bottom - other.bottom) < _shift(c) / 2


def _with_spaces(row: list[Character], spaced: set[int]) -> list[Character]:
    """画了空格又真的空开了的, 和没画但离得远的, 都有空格"""

    wide = [is_wide(c.text[-1]) for c in row]
    gaps = [(b.left - a.right, x + y) for (a, b), (x, y) in zip(pairwise(row), pairwise(wide), strict=True)]
    """相邻两个字的距离, 和其中有几个是中文"""
    # 两端对齐和分散对齐会把整行的字一起拉开, 那不是空格
    usual_wide = _usual([gap for gap, count in gaps if count == 2])
    usual_narrow = _usual([gap for i, (gap, count) in enumerate(gaps, 1) if count == 0 and i not in spaced])
    # 中文和西文之间本来就会空出四分之一到半个字
    limits = (0.15, usual_narrow), (0.6, 0), (0.4, usual_wide)

    shown = row[:1]
    for i, (c, (gap, count)) in enumerate(zip(row[1:], gaps, strict=True), 1):
        least, usual = limits[count]
        if i in spaced:
            around = row[i - 1].text[-1] + c.text[0]
            least = -0.2 if around.isascii() and around.isalpha() else 0.1  # 斜体的 f 会伸到空格上面
        elif (row[i - 1].text[-1] in OPENING) != (c.text in CLOSING):  # 标点自己就占着一块空白, 空着的括号除外
            least = math.inf
        shown.append(replace(c, text=" " + c.text) if gap > usual + c.style.size * least else c)
    return shown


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
