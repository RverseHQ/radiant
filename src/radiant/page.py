import ctypes
import math
import re
from collections import Counter
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from functools import cache
from itertools import pairwise
from unicodedata import category, normalize

import pypdfium2.raw as pdfium
from pypdfium2 import PdfObject, PdfPage, PdfTextPage

from radiant.symbols import symbol

SUBSET = re.compile(r"^[A-Z]{6}\+")
"""字体名前面的编号, 表示只嵌入了用到的字"""

SYMBOL_FONTS = {"Wingdings-Regular": "Wingdings", "Wingdings2": "Wingdings 2", "SymbolMT": "Symbol"}
"""符号字体在 PDF 里的名字 -> 在 Word 里的名字"""

RADICALS = str.maketrans("⺠⻄⻅⻆⻉⻋⻓⻔⻘⻚⻛⻜⻝⻢⻣⻥⻦⻨⻩⻬⻮⻰", "民西见角贝车长门青页风飞食马骨鱼鸟麦黄齐齿龙")
"""有的字体把字写成长得一样的部首, 这些是 Unicode 没有规定对应关系的"""

THIN = 3
"""细到看上去是一条线"""


@dataclass(slots=True, eq=False)
class Box:
    """页面上的一块, 单位是磅, 原点在左下角"""

    left: float
    bottom: float
    right: float
    top: float

    @property
    def width(self) -> float:
        return self.right - self.left

    @property
    def height(self) -> float:
        return self.top - self.bottom

    @property
    def middle(self) -> float:
        """上下的正中"""

        return (self.bottom + self.top) / 2


@dataclass(slots=True, frozen=True)
class Style:
    """字的样子"""

    size: float
    font: str
    bold: bool
    angle: int
    """逆时针转了多少度"""
    invisible: bool
    """扫描件上盖的 OCR 文字是看不见的"""


@dataclass(slots=True)
class Character(Box):
    """画在页面上的一个字"""

    text: str
    style: Style


@dataclass(slots=True)
class Page:
    """一页上画的东西, 已经转到大多数字是正的方向"""

    characters: list[Character]
    tilted: list[Character]
    """方向和大多数字不同的, 各自转正"""
    rules: list[Box]
    """横线和竖线"""
    images: list[Box]
    has_drawings: bool
    """除了字和线还画了东西"""


def read_page(page: PdfPage) -> Page:
    """读出页面上画的东西"""

    characters = list(_characters(page.get_textpage()))
    angles = Counter(c.style.angle for c in characters if c.style.angle % 90 == 0)
    upright = max(angles, key=lambda angle: angles[angle], default=0)

    images, rules, has_drawings = [], [], False
    for drawing in page.get_objects([pdfium.FPDF_PAGEOBJ_PATH, pdfium.FPDF_PAGEOBJ_IMAGE]):
        box = Box(*drawing.get_bounds())
        is_image = drawing.type == pdfium.FPDF_PAGEOBJ_IMAGE
        if is_image and max(box.width, box.height) > THIN:  # 更小的图是点线上的点
            images.append(_turn(box, upright))
        elif min(box.width, box.height) < THIN:
            rules.append(_turn(box, upright))
            continue
        else:
            rules += [_turn(rule, upright) for rule in _rules(drawing)]
        has_drawings = True

    return Page(
        [c for c in characters if c.style.angle == upright],
        [c for c in characters if c.style.angle != upright],
        rules,
        images,
        has_drawings,
    )


def _characters(textpage: PdfTextPage) -> Iterator[Character]:
    """按画的顺序给出每个字, 各自转正"""

    styles: dict[int | None, Style] = {}
    advance = pdfium.FS_RECTF()
    x, y = ctypes.c_double(), ctypes.c_double()
    for i in range(textpage.count_chars()):
        if pdfium.FPDFText_IsGenerated(textpage, i):  # pdfium 猜的空格和换行
            continue
        source = pdfium.FPDFText_GetTextObject(textpage, i)
        address = ctypes.cast(source, ctypes.c_void_p).value
        if address not in styles:  # 一次画出来的字样子都相同
            styles[address] = _style(textpage, i)
        style = styles[address]
        pdfium.FPDFText_GetLooseCharBox(textpage, i, advance)
        box = _turn(Box(advance.left, advance.bottom, advance.right, advance.top), style.angle)
        # 有的字体把自己的高度说错了, 所以只信基线
        pdfium.FPDFText_GetCharOrigin(textpage, i, x, y)
        baseline = _turn(Box(x.value, y.value, x.value, y.value), style.angle).bottom
        text = _text(pdfium.FPDFText_GetUnicode(textpage, i), style.font)
        yield Character(box.left, baseline - style.size * 0.2, box.right, baseline + style.size * 0.8, text, style)


@cache
def _text(code: int, font: str) -> str:
    """一个字看上去是什么"""

    text = chr(code)
    if code == 2:  # pdfium 用它表示行末的连字符
        return "-"
    if "\u2e80" <= text <= "\u2fdf":
        return normalize("NFKC", text).translate(RADICALS)
    if category(text) in ("Cc", "Co") and not text.isspace():
        return symbol(SYMBOL_FONTS.get(font, font), code)
    return text


def _style(textpage: PdfTextPage, i: int) -> Style:
    """第 i 个字的样子"""

    matrix = pdfium.FS_MATRIX()
    pdfium.FPDFText_GetMatrix(textpage, i, matrix)
    name = ctypes.create_string_buffer(128)
    pdfium.FPDFText_GetFontInfo(textpage, i, name, 128, None)
    font = SUBSET.sub("", name.value.decode("utf-8", "replace"))
    mode = pdfium.FPDFTextObj_GetTextRenderMode(pdfium.FPDFText_GetTextObject(textpage, i))
    return Style(
        size=round(pdfium.FPDFText_GetFontSize(textpage, i) * math.hypot(matrix.c, matrix.d), 1),
        font=font,
        # 字体没有粗体时, Word 靠描边加粗
        bold=mode == pdfium.FPDF_TEXTRENDERMODE_FILL_STROKE
        or "Bold" in font
        or pdfium.FPDFText_GetFontWeight(textpage, i) > 500,
        angle=round(math.degrees(math.atan2(matrix.b, matrix.a))) % 360,
        invisible=mode == pdfium.FPDF_TEXTRENDERMODE_INVISIBLE,
    )


def _is_stroked(path: PdfObject) -> bool:
    """有没有描边, 只填色的是底纹"""

    fill, stroke = ctypes.c_int(), ctypes.c_int()
    pdfium.FPDFPath_GetDrawMode(path, fill, stroke)
    return bool(stroke.value)


def _outlines(path: PdfObject) -> list[list[tuple[float, float]]]:
    """一次可以画好几笔, 这里是每一笔经过的点"""

    matrix = path.get_matrix()
    x, y = ctypes.c_float(), ctypes.c_float()
    outlines: list[list[tuple[float, float]]] = []
    for i in range(pdfium.FPDFPath_CountSegments(path)):
        segment = pdfium.FPDFPath_GetPathSegment(path, i)
        pdfium.FPDFPathSegment_GetPoint(segment, x, y)
        if pdfium.FPDFPathSegment_GetType(segment) == pdfium.FPDF_SEGMENT_MOVETO:
            outlines.append([])
        outlines[-1].append(matrix.on_point(x.value, y.value))
        if pdfium.FPDFPathSegment_GetClose(segment):
            outlines[-1].append(outlines[-1][0])
    return outlines


def _rules(path: PdfObject) -> list[Box]:
    """一次画的东西里横的和竖的线, 只填色的只有细条才是线, 别的是底纹"""

    stroked = _is_stroked(path)
    boxes = []
    for points in _outlines(path):
        boxes += [_around(pair) for pair in pairwise(points)] if stroked else [_around(points)]
    return [box for box in boxes if min(box.width, box.height) < THIN < max(box.width, box.height)]


def _around(points: Iterable[tuple[float, float]]) -> Box:
    """正好围住这些点"""

    xs, ys = zip(*points, strict=True)
    return Box(min(xs), min(ys), max(xs), max(ys))


def _turn(box: Box, angle: int) -> Box:
    """绕原点顺时针转, 转了这么多度的字就正了"""

    if angle == 0:
        return box

    cos, sin = math.cos(math.radians(angle)), math.sin(math.radians(angle))
    x, y = (box.left + box.right) / 2, box.middle
    x, y = x * cos + y * sin, y * cos - x * sin
    width, height = (box.height, box.width) if angle in (90, 270) else (box.width, box.height)
    return Box(x - width / 2, y - height / 2, x + width / 2, y + height / 2)
