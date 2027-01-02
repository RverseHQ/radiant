from collections import Counter
from collections.abc import Iterator
from dataclasses import replace

from radiant.markdown import IMAGE
from radiant.pdf.box import Box, Pile
from radiant.pdf.characters import Character, Style
from radiant.pdf.lines import Line, alone, read_lines
from radiant.pdf.page import Page, Picture
from radiant.pdf.page_numbers import is_page_number
from radiant.pdf.pictures import visible_pictures

type Kind = Style | tuple[int, int, int]
"""一种水印: 字的样子, 或者图的大小和内容"""


class Watermarks:
    """水印和正文不在一层: 斜着, 半透明, 或者和正文叠在一起。全文只写一次"""

    def __init__(self) -> None:
        self.known: set[Kind] = set()
        """叠在正文上的, 别的页上也许正好落在空白处"""
        self.seen: dict[tuple[int, int, Kind], int] = {}
        """哪里有什么图, 是第几页先有的"""
        self.underlaid: set[Kind] = set()
        """垫在正文下面的图, 别的页的同一个地方也有才是水印, 不然可能是写着字的插图"""
        self.doubtful: dict[int, set[Kind]] = {}
        """每一页上有可能是水印, 又没叠在正文上的"""
        self.lines: dict[int, dict[object, Line]] = {}
        """每一页上揭下来的"""
        self.written: set[object] = set()

    def lift(self, page: Page, number: int) -> None:
        """从第几页上揭下水印"""

        unusual = unusual_styles(Counter(c.style for c in page.characters if not c.text.isspace()))
        self.known |= {style for style in unusual if is_over_body(style, page)}
        found = self.lift_text(page, number)
        pictures = visible_pictures(page)
        texts = Pile(visible_cores(page) if pictures or page.curves else [])
        found |= self.lift_pictures(page, number, pictures, texts)
        if any(texts.touches(core(curve)) for curve in page.curves):
            shape = frozenset((round(curve.width), round(curve.height)) for curve in page.curves)
            found[shape] = alone(IMAGE, page.curves[0], number)

        self.doubtful[number] = (unusual | {kind_of(picture) for picture in page.pictures}) - self.known
        self.lines[number] = found

    def lift_text(self, page: Page, number: int) -> dict[object, Line]:
        """先揭斜的, 剩下的是横着竖着的, 比如装订线旁边的字"""

        drawn = page.tilted + page.characters
        lifted = {style for style in {c.style for c in drawn} if style.angle % 90 or style.translucent or style in self.known}
        marks = [c for c in drawn if c.style in lifted] if lifted else []  # 大多数页没有水印, 不用逐字看
        if marks:
            page.characters = [c for c in page.characters if c.style not in lifted]
        sideways = read_lines([c for c in page.tilted if c.style not in lifted], number)
        return {line.text: line for line in read_marks(marks, number) if not is_page_number(line.text)} | {
            (line.text, round(line.left), round(line.middle)): line for line in sideways if not is_page_number(line.text)
        }

    def lift_pictures(self, page: Page, number: int, visible: list[Picture], texts: Pile) -> dict[object, Line]:
        kinds = {picture: kind_of(picture) for picture in visible}
        self.underlaid |= {kind for picture, kind in kinds.items() if texts.touches(core(picture))}
        places = {(round(picture.left), round(picture.bottom), kind) for picture, kind in kinds.items()}
        self.known |= {place[-1] for place in places if self.seen.setdefault(place, number) != number} & self.underlaid
        page.pictures = [picture for picture, kind in kinds.items() if kind not in self.known]
        return {kind: alone(IMAGE, picture, number) for picture, kind in kinds.items() if kind in self.known}

    def missed(self) -> Iterator[int]:
        """各页都看过才知道漏掉了水印的是第几张, 从 0 数起"""

        yield from [number - 1 for number, kinds in self.doubtful.items() if kinds & self.known]

    def first_seen(self, number: int) -> list[Line]:
        """前面的页上没有写过的"""

        fresh = {key: line for key, line in self.lines[number].items() if key not in self.written}
        self.written |= fresh.keys()
        return list(fresh.values())


def unusual_styles(styles: Counter[Style]) -> set[Style]:
    """浅色的和特别大的字"""

    sizes: Counter[float] = Counter()
    for style, count in styles.items():
        sizes[style.size] += 0 if style.pale else count
    usual = max(sizes, key=lambda size: sizes[size], default=0)
    return {style for style in styles if style.pale or style.size >= 3 * usual}


def is_over_body(style: Style, page: Page) -> bool:
    """和别的字叠在一起, 或者文件说它不是正文, 却又夹在正文中间。正常排版的字不会这样"""

    marks = [c for c in page.characters if c.style == style]
    others = [c for c in page.characters if c.style != style and not c.style.pale and not c.text.isspace()]
    body = [c.middle for c in others if not c.style.artifact]
    if style.artifact and body:
        low, high = min(body), max(body)
        if any(low < c.middle < high for c in marks):
            return True
    cores = Pile(map(core, others))
    return any(cores.touches(core(c)) for c in marks if not c.text.isspace())


def core(box: Box) -> Box:
    """中间的一半, 挨着的字边上会叠一点, 中间不会"""

    x, y = box.width / 4, box.height / 4
    return Box(box.left + x, box.bottom + y, box.right - x, box.top - y)


def visible_cores(page: Page) -> list[Box]:
    """看得见的字的中间"""

    return [core(c) for c in page.characters if not c.style.invisible and not c.text.isspace()]


def kind_of(picture: Picture) -> Kind:
    return round(picture.width), round(picture.height), picture.content


def read_marks(marks: list[Character], number: int) -> list[Line]:
    """水印照着画的顺序读, 接着往右画的是一行。铺得很密时上下左右会叠在一起, 看位置分不开"""

    drawn: list[list[Character]] = []
    last = None
    for c in marks:
        if last and last.style.angle == c.style.angle and last.left <= c.left and last.bottom < c.middle < last.top:
            drawn[-1].append(c)
        else:
            drawn.append([c])
        last = c
    lines = [line for string in drawn for line in read_lines(string, number)]
    return [replace(line, text=once(line.text)) for line in lines]


def once(text: str) -> str:
    """同样的字写了几遍的只留一遍, 空格不一定每遍都看得出"""

    places = [i for i, character in enumerate(text) if character != " "]
    bare = text.replace(" ", "")
    size = (bare + bare).find(bare, 1)  # 转几个字又和原来一样
    return text[: places[size]].rstrip() if 1 < size < len(bare) else text
