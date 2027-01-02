import ctypes
import math
from collections import Counter
from dataclasses import dataclass, replace
from functools import lru_cache
from typing import NamedTuple
from unicodedata import normalize

import pypdfium2.raw as pdfium
from pypdfium2 import PdfPage

from radiant.pdf.box import Box
from radiant.pdf.drawings import read_drawings
from radiant.pdf.fast import Handle, fast
from radiant.pdf.glyphs import ANONYMOUS, character, font_name
from radiant.pdf.ink import BLACK, Ink, read_ink
from radiant.pdf.sight import Sight
from radiant.pdf.strokes import THIN, draw_mode, is_curved, read_rules

TINY = 6
"""正文比这还小, 就是缩印的"""

READABLE = 10.5
"""平常的字号, 五号"""

TILE = 12
"""带花样的边框是用小图一段一段拼的, 每段不到这么长。扫描件也会切成细条, 但是长得多"""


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
    artifact: bool
    """文件自己说不是正文"""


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
    sight = Sight()
    inks: dict[int | None, tuple[Ink, bool]] = {}
    rules, curves, has_drawings = [], [], False
    for drawing in read_drawings(page):
        box = drawing.box
        if drawing.kind == pdfium.FPDF_PAGEOBJ_TEXT:
            source = drawing.handle
            ink = read_ink(drawing)
            inks[source] = ink, drawing.is_artifact
            sight.write(source, drawing, ink)
            if box.left == box.right and box.bottom == box.top:
                _thicken(drawing.handle)
            continue
        if drawing.kind == pdfium.FPDF_PAGEOBJ_PATH:
            if max(box.width, box.height) <= THIN:  # 插图常由上万个小点画成, 里面不会有线, 也垫不住字
                continue
            is_filled, is_stroked = draw_mode(drawing)
            ink = read_ink(drawing) if is_filled else BLACK
            if is_filled:
                sight.fill(ink, box)
                if (ink.is_translucent or ink.is_pale) and is_curved(drawing):
                    curves.append(box)
            if is_stroked or not ink.is_translucent:
                rules += read_rules(drawing, is_stroked)
        elif drawing.kind == pdfium.FPDF_PAGEOBJ_SHADING:  # 渐变的底
            sight.grounds.append(box)
        elif max(box.width, box.height) > TILE or round(min(box.width, box.height), 1) > THIN:
            content = fast.FPDFImageObj_GetImageDataRaw(drawing.handle, None, 0)
            sight.grounds.append(box)
            pictures.append(Picture(box.left, box.bottom, box.right, box.top, content, drawing.is_artifact))
        else:
            rules.append(box)
        has_drawings = has_drawings or min(box.width, box.height) >= THIN

    textpage = page.get_textpage()
    letters = ctypes.addressof(textpage.raw.contents), textpage.count_chars()
    characters = _characters(*letters, sight, inks)
    if has_drawings and not characters:  # 图纸的字是用线条画的, 上面盖着看不见的字, 说的就是画的什么
        sight.doubtful.clear()
        characters = _characters(*letters, sight, inks)
    # 图表的刻度常常竖着写, 数字比正文还多, 所以只数文字
    angles = Counter(
        c.style.angle for c in characters if c.style.angle % 90 == 0 and not c.style.translucent and c.text.isalpha()
    )
    upright = max(angles, key=lambda angle: angles[angle], default=0)
    return _enlarge(
        Page(
            page.get_height() if upright in (90, 270) else page.get_width(),
            [c for c in characters if c.style.angle == upright],
            [c for c in characters if c.style.angle != upright],
            [_turn(rule, upright) for rule in rules],
            [_turn(picture, upright) for picture in pictures],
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


def _characters(textpage: Handle, count: int, sight: Sight, inks: dict[int | None, tuple[Ink, bool]]) -> list[Character]:
    """按画的顺序, 每个看得见的字, 各自转正。每个字都要问好几次, 所以不经过 pypdfium2 的对象"""

    characters: list[Character] = []
    styles: dict[int | None, Style] = {}
    advance = pdfium.FS_RECTF()
    x, y = ctypes.c_double(), ctypes.c_double()
    to_advance, to_x, to_y = ctypes.byref(advance), ctypes.byref(x), ctypes.byref(y)
    last_level = last_place = None
    baseline = 0.0
    for i in range(count):
        fast.FPDFText_GetLooseCharBox(textpage, i, to_advance)
        left, bottom, right, top = advance.left, advance.bottom, advance.right, advance.top
        if left == right and fast.FPDFText_IsGenerated(textpage, i):  # pdfium 猜的空格和换行, 都没有宽度
            continue
        source = fast.FPDFText_GetTextObject(textpage, i)
        if source not in styles:  # 一次画出来的字样子都相同
            styles[source] = _style(textpage, i, *inks.get(source, (BLACK, False)))
        style = styles[source]
        if source in sight.doubtful and not sight.shows(source, Box(left, bottom, right, top)):
            continue
        # 有的字体把自己的高度说错了, 所以只信基线。一次画出来的字底边没动, 基线也就没动
        if (source, bottom) != last_level:
            fast.FPDFText_GetCharOrigin(textpage, i, to_x, to_y)
            baseline = _turn(Box(x.value, y.value, x.value, y.value), style.angle).bottom
            last_level = source, bottom
        if style.angle:
            box = _turn(Box(left, bottom, right, top), style.angle)
            left, right = box.left, box.right
        text = character(fast.FPDFText_GetUnicode(textpage, i), style.font)
        if "\uff10" <= text <= "\uff5a" and right - left < style.size * 0.97 and text.isalnum():
            text = normalize("NFKC", text)  # 方正的软件把半角的数字字母存成全角的编码
        if (source, left, right, bottom) == last_place:  # 连字 ﬀ 是一个字, 写着两个字母
            characters[-1].text += text
            continue
        last_place = source, left, right, bottom
        characters.append(Character(left, baseline - style.size * 0.2, right, baseline + style.size * 0.8, text, style))
    return characters


def _thicken(text: object) -> None:
    """没有墨的一串字 pdfium 读字时会跳过, 给它描一圈边就读得到了。多半是单独画的空格, 也可能是字体里缺了字形的字"""

    matrix = pdfium.FS_MATRIX()
    fast.FPDFPageObj_GetMatrix(text, matrix)
    fast.FPDFTextObj_SetTextRenderMode(text, pdfium.FPDF_TEXTRENDERMODE_STROKE)
    fast.FPDFPageObj_SetStrokeWidth(text, 1)
    fast.FPDFPageObj_SetMatrix(text, matrix)  # 这时才重新算有多大


def _style(textpage: Handle, i: int, ink: Ink, artifact: bool) -> Style:
    """第 i 个字的样子"""

    matrix = pdfium.FS_MATRIX()
    fast.FPDFText_GetMatrix(textpage, i, matrix)
    name = ctypes.create_string_buffer(128)
    fast.FPDFText_GetFontInfo(textpage, i, name, 128, None)
    text = fast.FPDFText_GetTextObject(textpage, i)
    if name.value.startswith(ANONYMOUS):
        fast.FPDFFont_GetFamilyName(fast.FPDFTextObj_GetFont(text), name, 128)
    mode = fast.FPDFTextObj_GetTextRenderMode(text)
    size = fast.FPDFText_GetFontSize(textpage, i)
    return _look(size, matrix.a, matrix.b, matrix.c, matrix.d, name.value, mode, ink, artifact)


@lru_cache(1 << 12)
def _look(size: float, a: float, b: float, c: float, d: float, name: bytes, mode: int, ink: Ink, artifact: bool) -> Style:
    """画法说明的样子。有的文件一次只画一个字, 但样子就那么几种"""

    font = font_name(name)
    return Style(
        size=round(abs(size) * math.hypot(c, d), 1),
        font=font,
        # 字体没有粗体时, Word 靠描边加粗
        bold=mode == pdfium.FPDF_TEXTRENDERMODE_FILL_STROKE or "Bold" in font,
        # 字号可以是负的, 那就又倒过来一次
        angle=round(math.degrees(math.atan2(b * size, a * size))) % 360,
        invisible=mode == pdfium.FPDF_TEXTRENDERMODE_INVISIBLE,
        translucent=ink.is_translucent,
        pale=ink.is_pale,
        artifact=artifact,
    )


def _turn[T: Box](box: T, angle: int) -> T:
    """绕原点顺时针转, 转了这么多度的字就正了"""

    if angle == 0:
        return box

    cos, sin = math.cos(math.radians(angle)), math.sin(math.radians(angle))
    x, y = (box.left + box.right) / 2, box.middle
    x, y = x * cos + y * sin, y * cos - x * sin
    width, height = (box.height, box.width) if angle in (90, 270) else (box.width, box.height)
    return replace(box, left=x - width / 2, bottom=y - height / 2, right=x + width / 2, top=y + height / 2)
