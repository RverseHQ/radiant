import ctypes

import pypdfium2.raw as pdfium
from pypdfium2 import PdfMatrix, PdfObject

from radiant.pdf.box import Box

WHITE = 250
"""红绿蓝都有这么亮, 在白纸上就看不出来"""


class Sight:
    """一页上哪些字看得见: 在纸上, 没有被剪掉, 也不和白纸一个颜色"""

    def __init__(self, paper: Box) -> None:
        self.paper = paper
        self.windows: dict[int, list[Box]] = {}
        """哪一次画的字只从哪里露出来, 没剪过的不在里面"""
        self.grounds: list[Box] = []
        """上了颜色的地方"""
        self.pictures: list[Box] = []
        self.backings: dict[int, tuple[list[Box], ...]] = {}
        """哪一次画的字要垫着什么才看得见。白字要垫着颜色, 透明的字是扫描件的 OCR 文字, 看见的是图上的字"""

    def write(self, text: PdfObject, box: Box, placement: PdfMatrix) -> None:
        """画了一串字"""

        source = ctypes.addressof(text.raw.contents)  # ty: ignore[missing-union-attribute]
        path = pdfium.FPDFPageObj_GetClipPath(text)
        windows = [_window(path, i, placement) for i in range(pdfium.FPDFClipPath_CountPaths(path))]
        if windows:
            self.windows[source] = windows

        color = _color(text)
        if not self.paper.touches(box):
            self.backings[source] = ()
        elif color is None or pdfium.FPDFTextObj_GetTextRenderMode(text) == pdfium.FPDF_TEXTRENDERMODE_INVISIBLE:
            self.backings[source] = (self.pictures,)
        elif min(color) >= WHITE:
            self.backings[source] = self.grounds, self.pictures

    def fill(self, shape: PdfObject, box: Box) -> None:
        """画了一个图形"""

        fill, stroke = ctypes.c_int(), ctypes.c_int()
        pdfium.FPDFPath_GetDrawMode(shape, fill, stroke)
        color = _color(shape)
        if fill.value and color and min(color) < WHITE:
            self.grounds.append(box)

    def shows(self, source: int, box: Box) -> bool:
        """哪一次画的一个字看不看得见。打印驱动会把一页切成几条, 切在字上就分两次各画半个, 所以露出一点就算"""

        if source in self.windows and not all(window.touches(box) for window in self.windows[source]):
            return False
        backings = self.backings.get(source)
        return backings is None or any(backing.touches(box) for boxes in backings for backing in boxes)


def _color(drawing: PdfObject) -> tuple[int, int, int] | None:
    """填的颜色, 透明的没有"""

    red, green, blue, opacity = (ctypes.c_uint() for _ in range(4))
    pdfium.FPDFPageObj_GetFillColor(drawing, red, green, blue, opacity)
    return (red.value, green.value, blue.value) if opacity.value else None


def _window(path: object, i: int, placement: PdfMatrix) -> Box:
    """剪出来的第几层, 围住它经过的点"""

    x, y = ctypes.c_float(), ctypes.c_float()
    points = []
    for k in range(pdfium.FPDFClipPath_CountPathSegments(path, i)):
        pdfium.FPDFPathSegment_GetPoint(pdfium.FPDFClipPath_GetPathSegment(path, i, k), x, y)
        points.append(placement.on_point(x.value, y.value))
    xs, ys = zip(*points, strict=True)
    return Box(min(xs), min(ys), max(xs), max(ys))
