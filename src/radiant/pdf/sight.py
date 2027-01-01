import ctypes
from collections.abc import Sequence

import pypdfium2.raw as pdfium
from pypdfium2 import PdfMatrix

from radiant.pdf.box import Box
from radiant.pdf.drawings import Drawing
from radiant.pdf.fast import Handle, fast
from radiant.pdf.ink import Ink


class Sight:
    """一页上哪些字看得见: 在纸上, 没有被剪掉, 也不和白纸一个颜色"""

    def __init__(self, paper: Box, pictures: Sequence[Box]) -> None:
        self.paper = paper
        self.grounds: list[Box] = []
        """上了颜色的地方"""
        self.pictures = pictures
        self.windows: dict[Handle, Box] = {}
        """剪成什么样, 键是剪裁路径第一段的地址。很多字共用一条路径"""
        self.doubtful: dict[int, tuple[list[Box], tuple[Sequence[Box], ...] | None]] = {}
        """哪一次画的字不一定看得见: 只从哪里露出来, 要垫着什么才看得见

        白字要垫着颜色, 透明的字是扫描件的 OCR 文字, 看见的是图上的字
        """

    def write(self, source: int, text: Drawing, ink: Ink) -> None:
        """画了一串字"""

        path = fast.FPDFPageObj_GetClipPath(text.handle)
        windows = [self.window_at(path, i, text.group.placement) for i in range(fast.FPDFClipPath_CountPaths(path))]
        backings = None
        if not self.paper.touches(text.box):
            backings = ()
        elif not ink.opacity or fast.FPDFTextObj_GetTextRenderMode(text.handle) == pdfium.FPDF_TEXTRENDERMODE_INVISIBLE:
            backings = (self.pictures,)
        elif ink.is_white:
            backings = self.grounds, self.pictures
        if backings is not None or not all(window.holds(text.box) for window in windows):
            self.doubtful[source] = windows, backings

    def window_at(self, path: Handle, i: int, placement: PdfMatrix) -> Box:
        """剪出来的第几层"""

        start = fast.FPDFClipPath_GetPathSegment(path, i, 0)
        if start not in self.windows:
            self.windows[start] = _window(path, i, placement)
        return self.windows[start]

    def fill(self, ink: Ink, box: Box) -> None:
        """填了一个图形"""

        if ink.opacity and not ink.is_white:
            self.grounds.append(box)

    def shows(self, source: int, box: Box) -> bool:
        """其中的一个字看不看得见。打印驱动会把一页切成几条, 切在字上就分两次各画半个, 所以露出一点就算"""

        windows, backings = self.doubtful[source]
        if not all(window.touches(box) for window in windows):
            return False
        return backings is None or any(backing.touches(box) for boxes in backings for backing in boxes)


def _window(path: Handle, i: int, placement: PdfMatrix) -> Box:
    """剪出来的第几层, 围住它经过的点"""

    x, y = ctypes.c_float(), ctypes.c_float()
    points = []
    for k in range(fast.FPDFClipPath_CountPathSegments(path, i)):
        fast.FPDFPathSegment_GetPoint(fast.FPDFClipPath_GetPathSegment(path, i, k), x, y)
        points.append(placement.on_point(x.value, y.value))
    xs, ys = zip(*points, strict=True)
    return Box(min(xs), min(ys), max(xs), max(ys))
