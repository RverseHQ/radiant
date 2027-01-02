import ctypes
import math
from dataclasses import dataclass, replace
from functools import lru_cache
from typing import NamedTuple
from unicodedata import normalize

import pypdfium2.raw as pdfium
from pypdfium2 import PdfPage

from radiant.pdf.box import Box
from radiant.pdf.fast import Handle, fast
from radiant.pdf.glyphs import ANONYMOUS, character, font_name
from radiant.pdf.ink import BLACK, Ink
from radiant.pdf.sight import Sight


class Style(NamedTuple):
    """字的样子"""

    size: float = 0
    font: str = ""
    bold: bool = False
    angle: int = 0
    """逆时针转了多少度"""
    invisible: bool = False
    """扫描件上盖的 OCR 文字是看不见的"""
    translucent: bool = False
    """半透明, 正文不会这么画"""
    pale: bool = False
    """颜色浅, 比如水印的灰色"""
    artifact: bool = False
    """文件自己说不是正文"""


@dataclass(slots=True, eq=False)
class Character(Box):
    """画在页面上的一个字"""

    text: str
    style: Style


def read_characters(page: PdfPage, sight: Sight, inks: dict[Handle | None, tuple[Ink, bool]]) -> list[Character]:
    """按画的顺序, 每个看得见的字, 各自转正。每个字都要问好几次, 所以不经过 pypdfium2 的对象"""

    textpage = page.get_textpage()
    letters = ctypes.addressof(textpage.raw.contents)
    characters: list[Character] = []
    styles: dict[Handle | None, Style] = {}
    advance = pdfium.FS_RECTF()
    x, y = ctypes.c_double(), ctypes.c_double()
    to_advance, to_x, to_y = ctypes.byref(advance), ctypes.byref(x), ctypes.byref(y)
    last_level = last_place = None
    baseline = 0.0
    for i in range(textpage.count_chars()):
        fast.FPDFText_GetLooseCharBox(letters, i, to_advance)
        left, bottom, right, top = advance.left, advance.bottom, advance.right, advance.top
        if left == right and fast.FPDFText_IsGenerated(letters, i):  # pdfium 猜的空格和换行, 都没有宽度
            continue
        source = fast.FPDFText_GetTextObject(letters, i)
        if source not in styles:  # 一次画出来的字样子都相同
            styles[source] = read_style(letters, i, *inks.get(source, (BLACK, False)))
        style = styles[source]
        if source in sight.doubtful and not sight.shows(source, Box(left, bottom, right, top)):
            continue
        # 有的字体把自己的高度说错了, 所以只信基线。一次画出来的字底边没动, 基线也就没动
        if (source, bottom) != last_level:
            fast.FPDFText_GetCharOrigin(letters, i, to_x, to_y)
            baseline = turn(Box(x.value, y.value, x.value, y.value), style.angle).bottom
            last_level = source, bottom
        if style.angle:
            box = turn(Box(left, bottom, right, top), style.angle)
            left, right = box.left, box.right
        text = character(fast.FPDFText_GetUnicode(letters, i), style.font)
        if "\uff10" <= text <= "\uff5a" and right - left < style.size * 0.97 and text.isalnum():
            text = normalize("NFKC", text)  # 方正的软件把半角的数字字母存成全角的编码
        if (source, left, right, bottom) == last_place:  # 连字 ﬀ 是一个字, 写着两个字母
            characters[-1].text += text
            continue
        last_place = source, left, right, bottom
        characters.append(Character(left, baseline - style.size * 0.2, right, baseline + style.size * 0.8, text, style))
    return characters


def thicken(text: Handle) -> None:
    """没有墨的字 pdfium 会跳过, 给它描一圈边就读得到了。多半是单独画的空格, 也可能是字体里缺了字形的字"""

    matrix = pdfium.FS_MATRIX()
    fast.FPDFPageObj_GetMatrix(text, matrix)
    fast.FPDFTextObj_SetTextRenderMode(text, pdfium.FPDF_TEXTRENDERMODE_STROKE)
    fast.FPDFPageObj_SetStrokeWidth(text, 1)
    fast.FPDFPageObj_SetMatrix(text, matrix)  # 这时才重新算有多大


def read_style(letters: Handle, i: int, ink: Ink, is_artifact: bool) -> Style:
    """第 i 个字的样子"""

    matrix = pdfium.FS_MATRIX()
    fast.FPDFText_GetMatrix(letters, i, matrix)
    name = ctypes.create_string_buffer(128)
    fast.FPDFText_GetFontInfo(letters, i, name, 128, None)
    text = fast.FPDFText_GetTextObject(letters, i)
    if name.value.startswith(ANONYMOUS):
        fast.FPDFFont_GetFamilyName(fast.FPDFTextObj_GetFont(text), name, 128)
    mode = fast.FPDFTextObj_GetTextRenderMode(text)
    size = fast.FPDFText_GetFontSize(letters, i)
    return make_style(size, matrix.a, matrix.b, matrix.c, matrix.d, name.value, mode, ink, is_artifact)


@lru_cache(1 << 12)
def make_style(
    size: float, a: float, b: float, c: float, d: float, name: bytes, mode: int, ink: Ink, is_artifact: bool
) -> Style:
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
        artifact=is_artifact,
    )


def turn[T: Box](box: T, angle: int) -> T:
    """绕原点顺时针转, 转了这么多度的字就正了"""

    if angle == 0:
        return box

    cos, sin = math.cos(math.radians(angle)), math.sin(math.radians(angle))
    x, y = box.center * cos + box.middle * sin, box.middle * cos - box.center * sin
    width, height = (box.height, box.width) if angle in (90, 270) else (box.width, box.height)
    return replace(box, left=x - width / 2, bottom=y - height / 2, right=x + width / 2, top=y + height / 2)
