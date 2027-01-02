import ctypes

from pypdfium2 import PdfMatrix

from radiant.pdf.box import Box
from radiant.pdf.drawings import Drawing
from radiant.pdf.fast import Handle, fast
from radiant.pdf.ink import Ink


class Sight:
    """一页上哪些字看得见: 没有被剪掉, 也不是白纸上的白字"""

    def __init__(self) -> None:
        self.grounds: list[Box] = []
        """上了颜色的地方和图"""
        self.windows: dict[Handle, Box] = {}
        """剪成什么样, 键是剪裁路径第一段的地址。很多字共用一条路径"""
        self.doubtful: dict[int, tuple[list[Box], bool]] = {}
        """哪一次画的字不一定看得见: 只从哪里露出来, 是不是白字"""

    def write(self, source: int, text: Drawing, ink: Ink) -> None:
        """画了一串字"""

        path = fast.FPDFPageObj_GetClipPath(text.handle)
        windows = [self.window_at(path, i, text.group.placement) for i in range(fast.FPDFClipPath_CountPaths(path))]
        if ink.is_white or not all(window.holds(text.box) for window in windows):
            self.doubtful[source] = windows, ink.is_white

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

        windows, is_white = self.doubtful[source]
        is_cut = not all(window.touches(box) for window in windows)
        return not is_cut and (not is_white or any(ground.touches(box) for ground in self.grounds))


def _window(path: Handle, i: int, placement: PdfMatrix) -> Box:
    """剪出来的第几层, 围住它经过的点"""

    x, y = ctypes.c_float(), ctypes.c_float()
    points = []
    for k in range(fast.FPDFClipPath_CountPathSegments(path, i)):
        fast.FPDFPathSegment_GetPoint(fast.FPDFClipPath_GetPathSegment(path, i, k), x, y)
        points.append(placement.on_point(x.value, y.value))
    xs, ys = zip(*points, strict=True)
    return Box(min(xs), min(ys), max(xs), max(ys))
