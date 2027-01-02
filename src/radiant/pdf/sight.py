import ctypes

from pypdfium2 import PdfMatrix

from radiant.pdf.box import Box, around
from radiant.pdf.drawings import Drawing
from radiant.pdf.fast import Handle, fast
from radiant.pdf.ink import Ink


class Sight:
    """一页上哪些字看得见: 没有被剪掉, 也不是白纸上的白字"""

    def __init__(self) -> None:
        self.grounds: list[Box] = []
        """上了颜色的地方和图, 白字印在上面才看得见"""
        self.windows: dict[Handle, Box] = {}
        """剪成什么样, 键是剪裁路径第一段的地址。很多字共用一条路径"""
        self.doubtful: dict[Handle, tuple[list[Box], bool]] = {}
        """哪一次画的字不一定看得见: 只从哪里露出来, 是不是白字"""

    def write(self, text: Drawing, ink: Ink) -> None:
        """一次画了几个字"""

        path = fast.FPDFPageObj_GetClipPath(text.handle)
        windows = [self.window(path, i, text.group.placement) for i in range(fast.FPDFClipPath_CountPaths(path))]
        if ink.is_white or not all(window.holds(text.box) for window in windows):
            self.doubtful[text.handle] = windows, ink.is_white

    def window(self, path: Handle, i: int, placement: PdfMatrix) -> Box:
        """第几层剪裁露出来的地方"""

        start = fast.FPDFClipPath_GetPathSegment(path, i, 0)
        if start not in self.windows:
            x, y = ctypes.c_float(), ctypes.c_float()
            points = []
            for k in range(fast.FPDFClipPath_CountPathSegments(path, i)):
                fast.FPDFPathSegment_GetPoint(fast.FPDFClipPath_GetPathSegment(path, i, k), x, y)
                points.append(placement.on_point(x.value, y.value))
            self.windows[start] = around(points)
        return self.windows[start]

    def shows(self, source: Handle | None, box: Box) -> bool:
        """其中的一个字看不看得见。打印驱动会把一页切成几条, 切在字上就分两次各画半个, 所以露出一点就算"""

        if source not in self.doubtful:
            return True
        windows, is_white = self.doubtful[source]
        is_cut = not all(window.touches(box) for window in windows)
        return not is_cut and (not is_white or any(ground.touches(box) for ground in self.grounds))
