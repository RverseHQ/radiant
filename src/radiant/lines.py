import re
from collections import Counter
from dataclasses import dataclass, replace

from radiant.markdown import IMAGE
from radiant.page import Box, Character, Page, Style

OPENING = "（《“‘【〔「『([<"
"""不能放在行尾的标点"""

CLOSING = "，。、；：？！）》”’】〕」』,.;:?!)]>%"
"""不能放在行首的标点"""

LABEL = re.compile(
    r"[（(]?[\d.]+[)）、.．]?|[（(]?[一二三四五六七八九十]+[)）、]|第[\d一二三四五六七八九十百]+[章节条]|\w{2,4}[:：]|[^\w《（“]"
)
"""段落开头的编号和“附件：”“抄送：”"""

REPEATED = re.compile(r"^(.+?)( \1)+$")
"""同样的字写了几遍"""


@dataclass(slots=True)
class Line(Box):
    """看上去在同一行的字"""

    page: int
    text: str
    style: Style
    """这一行大多数字的样子"""
    is_uniform: bool
    """字号和粗细从头到尾一样"""
    first_word: float
    """第一个词的宽度, 上一行剩下的地方不够放才会换行"""
    hanging: float
    """编号后面第一个字的位置, 悬挂缩进的段落从第二行起和它对齐"""
    is_alone: bool
    """自成一行, 不和前后相接: 图片, 表格里的行"""


def read_lines(page: Page, number: int) -> list[Line]:
    """从上到下的各行, 图片也是一行"""

    if page.is_blank:
        return []
    if _is_garbled(page.characters) or not (page.characters or page.pictures):
        return [_picture(Box(0, 0, 0, 0), number)]

    borders = [rule for rule in page.rules if rule.height > rule.width]
    lines = [_line(row, borders, number) for row in _rows(page.characters)]
    lines += [_picture(box, number) for box in _pictures(page)]
    return sorted(lines, key=lambda line: -line.middle)


def read_tilted(page: Page, number: int) -> list[Line]:
    """斜着和竖着的字, 多半是水印, 一行里重复几遍的只留一遍"""

    lines = [_line(row, [], number) for row in _rows(page.tilted)]
    return [replace(line, text=REPEATED.sub(r"\1", line.text)) for line in lines]


def _is_garbled(characters: list[Character]) -> bool:
    """字体没有说明各个字是什么, 就会读出中文文件里没有的字。正常的页几乎没有这样的字"""

    texts = [c.text for c in characters if not c.text.isspace()]
    return sum(not text.encode("gbk", "ignore") for text in texts) > len(texts) / 10


def _pictures(page: Page) -> list[Box]:
    """看得见的图, 切成几条的拼回一张"""

    pictures: list[Box] = []
    for image in sorted(page.pictures, key=lambda image: -image.top):
        last = pictures[-1] if pictures else None
        if last and image.top > last.bottom - 1 and image.left < last.right + 1 and image.right > last.left - 1:
            last.left, last.right = min(last.left, image.left), max(last.right, image.right)
            last.bottom = min(last.bottom, image.bottom)
        else:
            pictures.append(image)
    return [p for p in pictures if min(p.width, p.height) > 12 and not _is_scan(p, page.characters)]


def _is_scan(picture: Box, characters: list[Character]) -> bool:
    """盖了 OCR 文字层的扫描件, 字已经读到了"""

    on = [
        c.style.invisible
        for c in characters
        if picture.left < c.left < picture.right and picture.bottom < c.middle < picture.top and not c.text.isspace()
    ]
    return sum(on) > len(on) / 2


def _picture(box: Box, number: int) -> Line:
    """图片按上边缘排在字中间"""

    style = Style(0, "", False, 0, False)
    return Line(box.left, box.top, box.right, box.top, number, IMAGE, style, False, 0, 0, True)


def _rows(characters: list[Character]) -> list[list[Character]]:
    """把高低差不多的字归成一行, 从左到右排好"""

    rows: list[list[Character]] = []
    for character in sorted(characters, key=lambda c: -c.middle):
        if rows and rows[-1][0].bottom < character.middle < rows[-1][0].top:
            rows[-1].append(character)
        else:
            rows.append([character])
    return [sorted(row, key=lambda c: c.left) for row in rows if any(not c.text.isspace() for c in row)]


def _line(row: list[Character], borders: list[Box], number: int) -> Line:
    middle = row[0].middle
    crossing = [border.left for border in borders if border.bottom < middle < border.top]
    text, spaced = "", False
    shown: list[Character] = []
    for character in row:
        if character.text.isspace():
            spaced = True
            continue
        if shown:
            before = shown[-1]
            if before.text == character.text and character.left - before.left < character.width / 2:
                continue  # 错开一点再画一遍是为了加粗
            if any(before.right - 1 < x < character.left + 1 for x in crossing):
                text += " | "
            elif character.left - before.right > _space(before, character, spaced):
                text += " "
        text += character.text
        shown.append(character)
        spaced = False

    left, right = shown[0].left, shown[-1].right
    styles = Counter(c.style for c in shown if is_wide(c.text)) or Counter(c.style for c in shown)
    return Line(
        left,
        min(c.bottom for c in shown),
        right,
        max(c.top for c in shown),
        number,
        text,
        styles.most_common(1)[0][0],
        len({(style.size, style.bold) for style in styles}) == 1,
        _first_word(shown),
        _hanging(shown),
        # 左右边框以外还有竖线, 就是分了格的
        any(x < left for x in crossing) and any(x > right for x in crossing) and len({round(x / 3) for x in crossing}) > 2,
    )


def _space(before: Character, after: Character, spaced: bool) -> float:
    """两个字离多远看上去有空格"""

    if spaced:
        return after.style.size * 0.1
    return after.style.size * (0.5 if is_wide(before.text) or is_wide(after.text) else 0.15)


def _first_word(row: list[Character]) -> float:
    """第一个词的宽度, 连同不能放在行尾和行首的标点"""

    end = 0
    while end < len(row) - 1 and row[end].text in OPENING:
        end += 1
    end += 1
    while end < len(row) and not is_wide(row[end - 1].text) and not is_wide(row[end].text):
        if row[end].left - row[end - 1].right > _space(row[end - 1], row[end], False):
            break
        end += 1
    while end < len(row) and row[end].text in CLOSING:
        end += 1
    return row[end - 1].right - row[0].left


def _hanging(row: list[Character]) -> float:
    label = LABEL.match("".join(c.text for c in row))
    return row[label.end()].left if label and label.end() < len(row) else row[0].left


def is_wide(text: str) -> bool:
    """中文和全角标点"""

    return "\u2e80" <= text <= "\uffef"
