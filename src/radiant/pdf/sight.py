import ctypes
from collections.abc import Sequence

import pypdfium2.raw as pdfium
from pypdfium2 import PdfMatrix

from radiant.pdf.box import Box
from radiant.pdf.drawings import Drawing
from radiant.pdf.ink import Ink


class Sight:
    """一页上哪些字看得见: 在纸上, 没有被剪掉, 也不和白纸一个颜色"""

    def __init__(self, paper: Box, pictures: Sequence[Box]) -> None:
        self.paper = paper
        self.windows: dict[int, list[Box]] = {}
        """哪一次画的字只从哪里露出来, 没剪到的不在里面"""
        self.grounds: list[Box] = []
        """上了颜色的地方"""
        self.pictures = pictures
        self.backings: dict[int, tuple[Sequence[Box], ...]] = {}
        """哪一次画的字要垫着什么才看得见。白字要垫着颜色, 透明的字是扫描件的 OCR 文字, 看见的是图上的字"""

    def write(self, source: int, text: Drawing, ink: Ink) -> None:
        """画了一串字"""

        box = text.box
        path = pdfium.FPDFPageObj_GetClipPath(text.handle)
        windows = [_window(path, i, text.group.placement) for i in range(pdfium.FPDFClipPath_CountPaths(path))]
        if not all(window.holds(box) for window in windows):
            self.windows[source] = windows

        if not self.paper.touches(box):
            self.backings[source] = ()
        elif not ink.opacity or pdfium.FPDFTextObj_GetTextRenderMode(text.handle) == pdfium.FPDF_TEXTRENDERMODE_INVISIBLE:
            self.backings[source] = (self.pictures,)
        elif ink.is_white:
            self.backings[source] = self.grounds, self.pictures

    def fill(self, ink: Ink, box: Box) -> None:
        """填了一个图形"""

        if ink.opacity and not ink.is_white:
            self.grounds.append(box)

    def is_certain(self, source: int) -> bool:
        """整串都看得见, 不用一个个字问"""

        return source not in self.windows and source not in self.backings

    def shows(self, source: int, box: Box) -> bool:
        """哪一次画的一个字看不看得见。打印驱动会把一页切成几条, 切在字上就分两次各画半个, 所以露出一点就算"""

        if source in self.windows and not all(window.touches(box) for window in self.windows[source]):
            return False
        backings = self.backings.get(source)
        return backings is None or any(backing.touches(box) for boxes in backings for backing in boxes)


def _window(path: object, i: int, placement: PdfMatrix) -> Box:
    """剪出来的第几层, 围住它经过的点"""

    x, y = ctypes.c_float(), ctypes.c_float()
    points = []
    for k in range(pdfium.FPDFClipPath_CountPathSegments(path, i)):
        pdfium.FPDFPathSegment_GetPoint(pdfium.FPDFClipPath_GetPathSegment(path, i, k), x, y)
        points.append(placement.on_point(x.value, y.value))
    xs, ys = zip(*points, strict=True)
    return Box(min(xs), min(ys), max(xs), max(ys))
