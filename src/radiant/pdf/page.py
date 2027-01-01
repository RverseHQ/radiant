import ctypes
import math
import re
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass, replace
from functools import cache
from itertools import pairwise
from typing import NamedTuple
from unicodedata import category, normalize

import pypdfium2.raw as pdfium
from pypdfium2 import PdfMatrix, PdfObject, PdfPage

from radiant.pdf.box import Box
from radiant.pdf.ink import BLACK, Ink, is_artifact, read_ink
from radiant.pdf.sight import Sight
from radiant.symbols import STANDARD, SYMBOLS, symbol

SUBSET = re.compile(r"^[A-Z]{6}\+")
"""字体名前面的编号, 表示只嵌入了用到的字"""

ANONYMOUS = b"CIDFont+"
"""Windows 自带的 PDF 打印机把字体都改名叫 CIDFont+F1 这样, 真名只在嵌入的字体里"""

SYMBOL_FONTS = {"Wingdings-Regular": "Wingdings", "Wingdings2": "Wingdings 2", "SymbolMT": "Symbol"}
"""符号字体在 PDF 里的名字 -> 在 Word 里的名字"""

RADICALS = str.maketrans("⺠⻄⻅⻆⻉⻋⻓⻔⻘⻚⻛⻜⻝⻢⻣⻥⻦⻨⻩⻬⻮⻰", "民西见角贝车长门青页风飞食马骨鱼鸟麦黄齐齿龙")
"""有的字体把字写成长得一样的部首, 这些是 Unicode 没有规定对应关系的"""

TINY = 6
"""正文比这还小, 就是缩印的"""

READABLE = 10.5
"""平常的字号, 五号"""

UNKNOWN = "\ufffd"
"""字体没有说明是什么的字"""

THIN = 3
"""细到看上去是一条线"""

TILE = 12
"""带花样的边框是用小图一段一段拼的, 每段不到这么长。扫描件也会切成细条, 但是长得多"""

CURVED = 12
"""转成曲线的一个字至少有这么多个点, 圆角的框没有"""

text_object_at = ctypes.CFUNCTYPE(ctypes.c_void_p, ctypes.c_void_p, ctypes.c_int)(
    ctypes.cast(pdfium.FPDFText_GetTextObject, ctypes.c_void_p).value or 0
)
"""第几个字是哪一次画的, 只要地址, 比 pypdfium2 包好的指针快一倍"""


class Style(NamedTuple):
    """字的样子"""

    size: float
    font: str
    bold: bool
    angle: int
    """逆时针转了多少度"""
    invisible: bool
    """扫描件上盖的 OCR 文字是看不见的"""
    translucent: bool = False
    """半透明, 正文不会这么画"""
    pale: bool = False
    """颜色浅, 比如水印的灰色"""
    artifact: bool = False
    """文件自己说不是正文"""


@dataclass(slots=True)
class Character(Box):
    """画在页面上的一个字"""

    text: str
    style: Style


@dataclass(slots=True, eq=False)
class Picture(Box):
    """画在页面上的一张图"""

    content: int
    """在文件里占多少字节, 用来认出是不是同一张"""


@dataclass(slots=True)
class Page:
    """一页上画的东西, 已经转到大多数字是正的方向"""

    width: float
    """纸的宽度"""
    characters: list[Character]
    tilted: list[Character]
    """方向和大多数字不同的, 各自转正"""
    rules: list[Box]
    """横线和竖线"""
    images: list[Picture]
    curves: list[Box]
    """浅色的曲线图形, 比如 Word 把水印的字画成的曲线"""
    has_drawings: bool
    """除了字和线还画了东西"""


def read_page(page: PdfPage) -> Page:
    """读出页面上看得见的东西"""

    pictures: list[Picture] = []
    sight = Sight(Box(*page.get_bbox()), pictures)
    inks: dict[int | None, tuple[Ink, bool]] = {}
    blanks, rules, curves, has_drawings = [], [], [], False
    for drawing in page.get_objects([pdfium.FPDF_PAGEOBJ_TEXT, pdfium.FPDF_PAGEOBJ_PATH, pdfium.FPDF_PAGEOBJ_IMAGE]):
        placement = _placement(drawing)
        box = Box(*drawing.get_bounds())
        if drawing.container:
            box = Box(*placement.on_rect(box.left, box.bottom, box.right, box.top))
        if drawing.type == pdfium.FPDF_PAGEOBJ_TEXT:
            ink = read_ink(drawing)
            inks[ctypes.addressof(drawing.raw.contents)] = ink, is_artifact(drawing)
            sight.write(drawing, ink, box, placement)
            if box.left == box.right and box.bottom == box.top:
                blanks.append(_blank(drawing, placement))
            continue
        if drawing.type == pdfium.FPDF_PAGEOBJ_PATH:
            ink = read_ink(drawing)
            is_filled, is_stroked = _drawn(drawing)
            if is_filled:
                sight.fill(ink, box)
                if (ink.is_translucent or ink.is_pale) and _is_curved(drawing):
                    curves.append(box)
            is_dot = max(box.width, box.height) <= THIN  # 插图常由上万个小点画成, 里面不会有线
            if not is_dot and (is_stroked or not ink.is_translucent):
                rules += _rules(drawing, placement, is_stroked)
        elif max(box.width, box.height) > TILE or round(min(box.width, box.height), 1) > THIN:
            content = pdfium.FPDFImageObj_GetImageDataRaw(drawing, None, 0)
            pictures.append(Picture(box.left, box.bottom, box.right, box.top, content))
        else:
            rules.append(box)
        has_drawings = has_drawings or min(box.width, box.height) >= THIN

    textpage = page.get_textpage()
    characters = _characters(textpage.raw, textpage.count_chars(), sight, inks)
    angles = Counter(c.style.angle for c in characters if c.style.angle % 90 == 0 and not c.style.translucent)
    upright = max(angles, key=lambda angle: angles[angle], default=0)
    characters += blanks
    # 事后盖的水印画不画空格和正文无关
    if not any(
        c.text.isspace() and not c.style.translucent and not c.style.pale for c in characters if c.style.angle == upright
    ):
        characters += _guess_blanks(characters)
    return _enlarge(
        Page(
            page.get_height() if upright in (90, 270) else page.get_width(),
            [c for c in characters if c.style.angle == upright],
            [c for c in characters if c.style.angle != upright],
            [_turn(rule, upright) for rule in rules],
            [Picture(box.left, box.bottom, box.right, box.top, p.content) for p in pictures for box in [_turn(p, upright)]],
            [_turn(curve, upright) for curve in curves],
            has_drawings,
        )
    )


def _enlarge(page: Page) -> Page:
    """大表缩印在一页上, 字比线缝还密。放大到平常的字号, 后面就都一样读"""

    sizes = Counter(c.style.size for c in page.characters if not c.text.isspace())
    usual = max(sizes, key=lambda size: sizes[size], default=0)
    if not 0 < usual < TINY:
        return page

    scale = READABLE / usual
    for box in [*page.characters, *page.tilted, *page.rules, *page.images, *page.curves]:
        box.left, box.bottom, box.right, box.top = (x * scale for x in (box.left, box.bottom, box.right, box.top))
    for c in [*page.characters, *page.tilted]:
        c.style = c.style._replace(size=round(c.style.size * scale, 1))
    page.width *= scale
    return page


def _characters(
    textpage: ctypes._Pointer, count: int, sight: Sight, inks: dict[int | None, tuple[Ink, bool]]
) -> list[Character]:
    """按画的顺序, 每个看得见的字, 各自转正。每个字都要问好几次, 所以不经过 pypdfium2 的对象"""

    characters: list[Character] = []
    styles: dict[int | None, Style] = {}
    advance = pdfium.FS_RECTF()
    x, y = ctypes.c_double(), ctypes.c_double()
    to_advance, to_x, to_y = ctypes.byref(advance), ctypes.byref(x), ctypes.byref(y)
    last_level = last_place = None
    baseline = 0.0
    for i in range(count):
        pdfium.FPDFText_GetLooseCharBox(textpage, i, to_advance)
        left, bottom, right, top = advance.left, advance.bottom, advance.right, advance.top
        if left == right and pdfium.FPDFText_IsGenerated(textpage, i):  # pdfium 猜的空格和换行, 都没有宽度
            continue
        source = text_object_at(textpage, i)
        if source not in styles:  # 一次画出来的字样子都相同
            styles[source] = _style(textpage, i, *inks.get(source, (BLACK, False)))
        style = styles[source]
        if not sight.shows(source, Box(left, bottom, right, top)):
            continue
        # 有的字体把自己的高度说错了, 所以只信基线。一次画出来的字底边没动, 基线也就没动
        if (source, bottom) != last_level:
            pdfium.FPDFText_GetCharOrigin(textpage, i, to_x, to_y)
            baseline = _turn(Box(x.value, y.value, x.value, y.value), style.angle).bottom
            last_level = source, bottom
        if style.angle:
            box = _turn(Box(left, bottom, right, top), style.angle)
            left, right = box.left, box.right
        text = _text(pdfium.FPDFText_GetUnicode(textpage, i), style.font)
        if text == UNKNOWN and _is_blank(textpage, i):
            text = " "
        if (source, left, right, bottom) == last_place:  # 连字 ﬀ 是一个字, 写着两个字母
            characters[-1].text += text
            continue
        last_place = source, left, right, bottom
        characters.append(Character(left, baseline - style.size * 0.2, right, baseline + style.size * 0.8, text, style))
    return characters


def _blank(drawing: PdfObject, placement: PdfMatrix) -> Character:
    """单独画的空格, 没有墨, pdfium 不当它是字"""

    matrix = drawing.get_matrix().multiply(placement)
    style = Style(0, "", False, round(math.degrees(math.atan2(matrix.b, matrix.a))) % 360, False)
    box = _turn(Box(matrix.e, matrix.f, matrix.e, matrix.f), style.angle)
    return Character(box.left, box.bottom, box.right, box.top, " ", style)


def _guess_blanks(characters: list[Character]) -> list[Character]:
    """有的软件不画空格, 西文换了一行就当行末有一个"""

    return [
        replace(before, left=before.right, text=" ")
        for before, after in pairwise(characters)
        if before.bottom != after.bottom and not is_wide(before.text) and not is_wide(after.text)
    ]


def is_wide(text: str) -> bool:
    """中文和全角标点"""

    return "\u2e80" <= text <= "\uffef"


@cache
def _text(code: int, font: str) -> str:
    """一个字看上去是什么"""

    text = chr(code)
    if code == 2:  # pdfium 用它表示行末的连字符
        return "-"
    if "\u2e80" <= text <= "\u2fdf":
        return normalize("NFKC", text).translate(RADICALS)
    font = SYMBOL_FONTS.get(font, font)
    # 符号字体的字有的写成普通字母, Symbol 里别的字已经是对的
    if (font in SYMBOLS or font.startswith("Wingdings")) and (
        text.isascii() and text.isalpha() or font != "Symbol" and code < 0x100 and not text.isspace()
    ):
        return symbol(font, code)
    if category(text) == "Co":
        return STANDARD.get(text) or symbol(font, code)
    return UNKNOWN if category(text) in ("Cc", "Cn") and not text.isspace() else text


def _is_blank(textpage: ctypes._Pointer, i: int) -> bool:
    """第 i 个字没有墨"""

    left, right, bottom, top = (ctypes.c_double() for _ in range(4))
    pdfium.FPDFText_GetCharBox(textpage, i, left, right, bottom, top)
    return left.value == right.value or bottom.value == top.value


def _font_name(name: bytes) -> str:
    """该用 UTF-8, 但不少中文软件直接写 GBK"""

    try:
        return name.decode()
    except UnicodeDecodeError:
        return name.decode("gb18030", "replace")


def _style(textpage: ctypes._Pointer, i: int, ink: Ink, artifact: bool) -> Style:
    """第 i 个字的样子"""

    matrix = pdfium.FS_MATRIX()
    pdfium.FPDFText_GetMatrix(textpage, i, matrix)
    name = ctypes.create_string_buffer(128)
    pdfium.FPDFText_GetFontInfo(textpage, i, name, 128, None)
    text = pdfium.FPDFText_GetTextObject(textpage, i)
    if name.value.startswith(ANONYMOUS):
        pdfium.FPDFFont_GetFamilyName(pdfium.FPDFTextObj_GetFont(text), name, 128)
    font = SUBSET.sub("", _font_name(name.value))
    mode = pdfium.FPDFTextObj_GetTextRenderMode(text)
    size = pdfium.FPDFText_GetFontSize(textpage, i)
    return Style(
        size=round(abs(size) * math.hypot(matrix.c, matrix.d), 1),
        font=font,
        # 字体没有粗体时, Word 靠描边加粗
        bold=mode == pdfium.FPDF_TEXTRENDERMODE_FILL_STROKE or "Bold" in font,
        # 字号可以是负的, 那就又倒过来一次
        angle=round(math.degrees(math.atan2(matrix.b * size, matrix.a * size))) % 360,
        invisible=mode == pdfium.FPDF_TEXTRENDERMODE_INVISIBLE,
        translucent=ink.is_translucent,
        pale=ink.is_pale,
        artifact=artifact,
    )


def _placement(drawing: PdfObject) -> PdfMatrix:
    """一组东西可以先画好, 再整个挪到页面上, 这里是从组里的坐标到页面上的。字不用管, pdfium 已经换好了"""

    matrix = PdfMatrix()
    while drawing.container:
        drawing = drawing.container
        matrix = matrix.multiply(drawing.get_matrix())
    return matrix


def _drawn(path: PdfObject) -> tuple[bool, bool]:
    """有没有填色, 有没有描边"""

    fill, stroke = ctypes.c_int(), ctypes.c_int()
    pdfium.FPDFPath_GetDrawMode(path, fill, stroke)
    return bool(fill.value), bool(stroke.value)


def _is_curved(path: PdfObject) -> bool:
    """弯弯曲曲, 像一个字"""

    count = pdfium.FPDFPath_CountSegments(path)
    segments = (pdfium.FPDFPath_GetPathSegment(path, i) for i in range(count))
    return count >= CURVED and any(pdfium.FPDFPathSegment_GetType(s) == pdfium.FPDF_SEGMENT_BEZIERTO for s in segments)


def _outlines(path: PdfObject, placement: PdfMatrix) -> list[list[tuple[float, float]]]:
    """一次可以画好几笔, 这里是每一笔经过的点"""

    matrix = path.get_matrix().multiply(placement)
    x, y = ctypes.c_float(), ctypes.c_float()
    to_x, to_y = ctypes.byref(x), ctypes.byref(y)
    outlines: list[list[tuple[float, float]]] = []
    for i in range(pdfium.FPDFPath_CountSegments(path)):
        segment = pdfium.FPDFPath_GetPathSegment(path, i)
        pdfium.FPDFPathSegment_GetPoint(segment, to_x, to_y)
        if pdfium.FPDFPathSegment_GetType(segment) == pdfium.FPDF_SEGMENT_MOVETO:
            outlines.append([])
        outlines[-1].append(matrix.on_point(x.value, y.value))
    return outlines


def _rules(path: PdfObject, placement: PdfMatrix, is_stroked: bool) -> list[Box]:
    """一次画的东西里横的和竖的线, 只填色的只有细条才是线, 别的是底纹"""

    boxes = []
    for points in _outlines(path, placement):
        boxes += [_around(pair) for pair in pairwise(points)] if is_stroked else [_around(points)]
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
