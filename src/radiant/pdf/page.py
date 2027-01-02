from collections import Counter
from dataclasses import dataclass

import pypdfium2.raw as pdfium
from pypdfium2 import PdfPage

from radiant.pdf.box import Box
from radiant.pdf.characters import Character, read_characters, thicken, turn
from radiant.pdf.drawings import Drawing, read_drawings
from radiant.pdf.fast import Handle, fast
from radiant.pdf.ink import BLACK, Ink, read_ink
from radiant.pdf.sight import Sight
from radiant.pdf.strokes import THIN, draw_mode, is_curved, read_rules

TINY = 6
"""正文比这还小, 就是缩印的"""

READABLE = 10.5
"""平常的字号, 五号"""

TILE = 12
"""带花样的边框是用小图一段一段拼的, 每段不到这么长。扫描件也会切成细条, 但是长得多"""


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
    pictures: list[Picture]
    curves: list[Box]
    """浅色的曲线图形, 比如 Word 把水印的字画成的曲线"""
    has_drawings: bool
    """除了字和线还画了东西"""


class Canvas:
    """照着画的顺序, 把一样样东西分开放"""

    def __init__(self) -> None:
        self.sight = Sight()
        self.inks: dict[Handle | None, tuple[Ink, bool]] = {}
        """每次画的字用什么墨, 文件是不是说它不是正文"""
        self.rules: list[Box] = []
        self.pictures: list[Picture] = []
        self.curves: list[Box] = []
        self.has_drawings = False

    def draw(self, drawing: Drawing) -> None:
        box = drawing.box
        if drawing.kind == pdfium.FPDF_PAGEOBJ_TEXT:
            self.write(drawing)
            return
        if drawing.kind == pdfium.FPDF_PAGEOBJ_PATH:
            if max(box.width, box.height) <= THIN:  # 插图常由上万个小点画成, 里面不会有线, 也垫不住字
                return
            self.trace(drawing)
        elif drawing.kind == pdfium.FPDF_PAGEOBJ_SHADING:  # 渐变的底
            self.sight.grounds.append(box)
        elif max(box.width, box.height) > TILE or round(min(box.width, box.height), 1) > THIN:
            content = fast.FPDFImageObj_GetImageDataRaw(drawing.handle, None, 0)
            self.sight.grounds.append(box)
            self.pictures.append(Picture(box.left, box.bottom, box.right, box.top, content, drawing.is_artifact))
        else:
            self.rules.append(box)
        self.has_drawings = self.has_drawings or min(box.width, box.height) >= THIN

    def write(self, text: Drawing) -> None:
        """一次画几个字"""

        ink = read_ink(text)
        self.inks[text.handle] = ink, text.is_artifact
        self.sight.write(text, ink)
        if text.box.width == 0:
            thicken(text.handle)

    def trace(self, path: Drawing) -> None:
        """画线, 或者填一块颜色"""

        is_filled, is_stroked = draw_mode(path)
        ink = read_ink(path) if is_filled else BLACK
        if is_filled and ink.opacity and not ink.is_white:
            self.sight.grounds.append(path.box)
        if is_filled and (ink.is_translucent or ink.is_pale) and is_curved(path):
            self.curves.append(path.box)
        if is_stroked or not ink.is_translucent:
            self.rules += read_rules(path, is_stroked)


def read_page(page: PdfPage) -> Page:
    """读出页面上看得见的东西"""

    canvas = Canvas()
    for drawing in read_drawings(page):
        canvas.draw(drawing)

    characters = read_characters(page, canvas.sight, canvas.inks)
    if canvas.has_drawings and not characters:  # 图纸的字是用线条画的, 上面盖着看不见的字, 说的就是画的什么
        canvas.sight.doubtful.clear()
        characters = read_characters(page, canvas.sight, canvas.inks)

    upright = usual_angle(characters)
    return enlarge(
        Page(
            page.get_height() if upright in (90, 270) else page.get_width(),
            [c for c in characters if c.style.angle == upright],
            [c for c in characters if c.style.angle != upright],
            [turn(rule, upright) for rule in canvas.rules],
            [turn(picture, upright) for picture in canvas.pictures],
            [turn(curve, upright) for curve in canvas.curves],
            canvas.has_drawings,
        )
    )


def usual_angle(characters: list[Character]) -> int:
    """大多数字的方向。图表的刻度常常竖着写, 数字比正文还多, 所以只数文字"""

    styles = [c.style for c in characters if c.text.isalpha()]
    angles = Counter(style.angle for style in styles if style.angle % 90 == 0 and not style.translucent)
    return max(angles, key=lambda angle: angles[angle], default=0)


def enlarge(page: Page) -> Page:
    """大表缩印在一页上, 字比线缝还密。放大到平常的字号, 后面就都一样读"""

    sizes = Counter(c.style.size for c in page.characters if not c.text.isspace())
    usual = max(sizes, key=lambda size: sizes[size], default=0)
    if not 0 < usual < TINY:
        return page

    scale = READABLE / usual
    for box in [*page.characters, *page.tilted, *page.rules, *page.pictures, *page.curves]:
        box.left, box.bottom, box.right, box.top = (x * scale for x in (box.left, box.bottom, box.right, box.top))
    for c in [*page.characters, *page.tilted]:
        c.style = c.style._replace(size=round(c.style.size * scale, 1))
    page.width *= scale
    return page
