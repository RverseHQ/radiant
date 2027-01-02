import ctypes
from collections.abc import Iterable
from itertools import pairwise

import pypdfium2.raw as pdfium

from radiant.pdf.box import Box
from radiant.pdf.drawings import Drawing
from radiant.pdf.fast import fast

THIN = 3
"""细到看上去是一条线"""

CURVED = 12
"""转成曲线的一个字至少有这么多个点, 圆角的框没有"""


def draw_mode(path: Drawing) -> tuple[bool, bool]:
    """有没有填色, 有没有描边"""

    fill, stroke = ctypes.c_int(), ctypes.c_int()
    fast.FPDFPath_GetDrawMode(path.handle, fill, stroke)
    return bool(fill.value), bool(stroke.value)


def is_curved(path: Drawing) -> bool:
    """弯弯曲曲, 像一个字"""

    count = fast.FPDFPath_CountSegments(path.handle)
    segments = (fast.FPDFPath_GetPathSegment(path.handle, i) for i in range(count))
    return count >= CURVED and any(fast.FPDFPathSegment_GetType(s) == pdfium.FPDF_SEGMENT_BEZIERTO for s in segments)


def _outlines(path: Drawing) -> list[list[tuple[float, float]]]:
    """一次可以画好几笔, 这里是每一笔经过的点"""

    matrix = path.matrix
    x, y = ctypes.c_float(), ctypes.c_float()
    to_x, to_y = ctypes.byref(x), ctypes.byref(y)
    outlines: list[list[tuple[float, float]]] = []
    for i in range(fast.FPDFPath_CountSegments(path.handle)):
        segment = fast.FPDFPath_GetPathSegment(path.handle, i)
        fast.FPDFPathSegment_GetPoint(segment, to_x, to_y)
        if fast.FPDFPathSegment_GetType(segment) == pdfium.FPDF_SEGMENT_MOVETO:
            outlines.append([])
        outlines[-1].append(matrix.on_point(x.value, y.value))
    return outlines


def read_rules(path: Drawing, is_stroked: bool) -> list[Box]:
    """一次画的东西里横的和竖的线, 只填色的只有细条才是线, 别的是底纹"""

    boxes = []
    for points in _outlines(path):
        boxes += [_around(pair) for pair in pairwise(points)] if is_stroked else [_around(points)]
    return [box for box in boxes if min(box.width, box.height) < THIN < max(box.width, box.height)]


def _around(points: Iterable[tuple[float, float]]) -> Box:
    """正好围住这些点"""

    xs, ys = zip(*points, strict=True)
    return Box(min(xs), min(ys), max(xs), max(ys))
