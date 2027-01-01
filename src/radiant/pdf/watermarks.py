from collections import Counter
from collections.abc import Iterator
from dataclasses import replace

from radiant.markdown import IMAGE
from radiant.pdf.lines import Line, alone, read_lines
from radiant.pdf.page import Box, Character, Page, Picture, Style
from radiant.pdf.pictures import visible_pictures

type Look = Style | tuple[int, int, int]
"""字的样子, 或者图的大小和内容"""


class Watermarks:
    """水印和正文不在一层: 斜着, 半透明, 或者和正文叠在一起。全文只写一次"""

    def __init__(self) -> None:
        self.known: set[Look] = set()
        """叠在正文上的样子, 别的页上也许正好落在空白处"""
        self.seen: set[tuple[int, int, Look]] = set()
        """前面的页上哪里有什么图"""
        self.underlaid: set[Look] = set()
        """垫在正文下面的图, 别的页的同一个地方也有才是水印, 不然可能是写着字的插图"""
        self.doubtful: dict[int, set[Look]] = {}
        """每一页上有可能是水印, 又没叠在正文上的"""
        self.lines: dict[int, dict[object, Line]] = {}
        """每一页上揭下来的"""
        self.written: set[object] = set()

    def lift(self, page: Page, number: int) -> None:
        """从第几页上揭下水印"""

        unusual = _unusual(Counter(c.style for c in page.characters if not c.text.isspace()))
        self.known |= {style for style in unusual if _is_over_body(style, page)}
        # 先揭斜的, 剩下的是横着竖着的, 比如装订线旁边的字
        styles = {c.style for c in page.tilted + page.characters}
        lifted = {style for style in styles if style.angle % 90 or style.translucent or style in self.known}
        marks = [c for c in page.tilted + page.characters if c.style in lifted] if lifted else []
        page.characters = [c for c in page.characters if c.style not in lifted] if lifted else page.characters
        sideways = [c for c in page.tilted if c.style not in lifted]
        lines = _read_marks(marks, number) + read_lines(sideways, number)

        pictures = visible_pictures(page)
        self.underlaid |= {_look(picture) for picture in pictures if _is_under_text(picture, page)}
        places = {(round(picture.left), round(picture.bottom), _look(picture)) for picture in pictures}
        self.known |= {look for _, _, look in places & self.seen} & self.underlaid
        self.seen |= places
        page.images = [picture for picture in pictures if _look(picture) not in self.known]
        found: dict[object, Line] = {
            _look(picture): alone(IMAGE, picture, number) for picture in pictures if _look(picture) in self.known
        }
        cores = [_core(c) for c in page.characters if not c.text.isspace()] if page.curves else []
        if any(curve.touches(core) for curve in map(_core, page.curves) for core in cores):
            shape = frozenset((round(curve.width), round(curve.height)) for curve in page.curves)
            found[shape] = alone(IMAGE, page.curves[0], number)

        self.doubtful[number] = (unusual | {_look(picture) for picture in page.images}) - self.known
        self.lines[number] = {line.text: line for line in lines if not line.is_page_number} | found

    def missed(self) -> Iterator[int]:
        """各页都看过才知道漏掉了水印的是第几张, 从 0 数起"""

        yield from [number - 1 for number, looks in self.doubtful.items() if looks & self.known]

    def first_seen(self, number: int) -> list[Line]:
        """前面的页上没有写过的"""

        fresh = {key: line for key, line in self.lines[number].items() if key not in self.written}
        self.written |= fresh.keys()
        return list(fresh.values())


def _unusual(styles: Counter[Style]) -> set[Style]:
    """浅色的和特别大的字"""

    sizes: Counter[float] = Counter()
    for style, count in styles.items():
        sizes[style.size] += 0 if style.pale else count
    usual = max(sizes, key=lambda size: sizes[size], default=0)
    return {style for style in styles if style.pale or style.size >= 3 * usual}


def _is_over_body(style: Style, page: Page) -> bool:
    """和别的字或者表格的线叠在一起, 或者文件说它不是正文, 却又夹在正文中间。正常排版的字不会这样"""

    marks = [c for c in page.characters if c.style == style]
    others = [c for c in page.characters if c.style != style and not c.style.pale and not c.text.isspace()]
    body = [c.middle for c in others if not c.style.artifact]
    if style.artifact and body and any(min(body) < c.middle < max(body) for c in marks):
        return True
    cores = [_core(box) for box in [*others, *page.rules]]
    return any(mark.touches(core) for mark in [_core(c) for c in marks if not c.text.isspace()] for core in cores)


def _core(box: Box) -> Box:
    """中间的一半, 挨着的字边上会叠一点, 中间不会"""

    x, y = box.width / 4, box.height / 4
    return Box(box.left + x, box.bottom + y, box.right - x, box.top - y)


def _is_under_text(picture: Picture, page: Page) -> bool:
    """正文写在图上"""

    return any(
        picture.left < c.left < picture.right and picture.bottom < c.middle < picture.top
        for c in page.characters
        if not c.style.invisible and not c.text.isspace()
    )


def _look(picture: Picture) -> Look:
    return round(picture.width), round(picture.height), picture.content


def _read_marks(marks: list[Character], number: int) -> list[Line]:
    """水印的各行。铺得很密时上下两行会叠在一起, 所以铺了几遍的照着画的顺序读, 接着往右画的算一串"""

    strokes: list[list[Character]] = []
    for c in marks:
        last = strokes[-1][-1] if strokes else None
        if last and last.style.angle == c.style.angle and last.left <= c.left and last.bottom < c.middle < last.top:
            strokes[-1].append(c)
        else:
            strokes.append([c])
    lines = [line for stroke in strokes for line in read_lines(stroke, number)]
    if len({line.text for line in lines}) == len(lines):
        angles = dict.fromkeys(c.style.angle for c in marks)
        lines = [line for angle in angles for line in read_lines([c for c in marks if c.style.angle == angle], number)]
    return [replace(line, text=_once(line.text)) for line in lines]


def _once(text: str) -> str:
    """同样的字写了几遍的只留一遍, 空格不一定每遍都看得出"""

    places = [i for i, character in enumerate(text) if character != " "]
    bare = text.replace(" ", "")
    size = (bare + bare).find(bare, 1)  # 转几个字又和原来一样
    return text[: places[size]].rstrip() if 1 < size < len(bare) else text
