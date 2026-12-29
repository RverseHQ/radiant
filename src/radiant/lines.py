import re
from collections import Counter
from dataclasses import dataclass, replace

from radiant.cells import Cell, Grid
from radiant.markdown import IMAGE
from radiant.page import Box, Character, Page, Style

OPENING = "（《“‘【〔「『([<"
"""不能放在行尾的标点"""

CLOSING = "，。、；：？！）》”’】〕」』,.;:?!)]>%"
"""不能放在行首的标点"""

LABEL = re.compile(
    r"[（(]?\d{1,2}[)）、.．](?!\d)|\d{1,2}([.．]\d{1,2})+|[（(]?[一二三四五六七八九十]+[)）、]"
    r"|第[\d一二三四五六七八九十百]+[章节条]|\w{2,8}[:：]|[①-⑳•●◆■▪➢❖·√-]"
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
    cell: Cell | None
    """在表格的哪一格里"""
    is_alone: bool
    """自成一行, 不和前后相接: 图片, 横跨几格的行"""


def read_lines(page: Page, number: int) -> list[Line]:
    """从上到下的各行, 图片也是一行"""

    if page.is_blank:
        return []
    if _is_garbled(page.characters) or not (page.characters or page.pictures):
        return [_picture(Box(0, 0, 0, 0), number)]

    lines = [_picture(box, number) for box in _pictures(page)]
    grid = Grid(page.rules)
    last = None
    for row in _rows(page.characters):
        pieces = grid.split(row)
        cells = [cell for cell, _ in pieces]
        if last in cells and len(pieces) > 1:  # 旁边居中的格不打断这一格里的字
            lines.append(_line([piece for cell, piece in pieces if cell != last], None, number))
            pieces = [(cell, piece) for cell, piece in pieces if cell == last]
        last = pieces[0][0] if len(pieces) == 1 else None
        lines.append(_line([piece for _, piece in pieces], last, number))
    return sorted(lines, key=lambda line: -line.middle)


def read_tilted(page: Page, number: int) -> list[Line]:
    """斜着和竖着的字, 多半是水印, 一行里重复几遍的只留一遍"""

    lines = [_line([row], None, number) for row in _rows(page.tilted)]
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
    return Line(box.left, box.top, box.right, box.top, number, IMAGE, style, False, 0, 0, None, True)


def _rows(characters: list[Character]) -> list[list[Character]]:
    """把高低差不多的字归成一行, 从左到右排好"""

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
    spaced = False
    for character in sorted(row, key=lambda c: c.left):
        last = visible[-1] if visible else None
        if character.text.isspace():
            spaced = True
        elif not last or character.text != last.text.strip() or character.left - last.left > character.width / 2:
            if last and character.left - last.right > _space(last, character, spaced):
                character = replace(character, text=" " + character.text)
            visible.append(character)
            spaced = False
    return visible


def _line(pieces: list[list[Character]], cell: Cell | None, number: int) -> Line:
    """一行字, 分在几格里的用竖线隔开"""

    row = [character for piece in pieces for character in piece]
    styles = Counter(c.style for c in row if is_wide(c.text[-1])) or Counter(c.style for c in row)
    return Line(
        row[0].left,
        min(c.bottom for c in row),
        row[-1].right,
        max(c.top for c in row),
        number,
        " | ".join("".join(c.text for c in piece).strip() for piece in pieces),
        styles.most_common(1)[0][0],
        len({(style.size, style.bold) for style in styles}) == 1,
        _first_word(row),
        _hanging(row),
        cell,
        len(pieces) > 1,
    )


def _space(before: Character, after: Character, spaced: bool) -> float:
    """两个字离多远看上去有空格"""

    if spaced:
        return after.style.size * 0.1
    return after.style.size * (0.5 if is_wide(before.text[-1]) or is_wide(after.text) else 0.15)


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
    """编号后面第一个字的位置, 没有编号就是第一个字的位置"""

    label = LABEL.match("".join(c.text[-1] for c in row))
    return row[label.end()].left if label and label.end() < len(row) else row[0].left


def is_wide(text: str) -> bool:
    """中文和全角标点"""

    return "\u2e80" <= text <= "\uffef"
