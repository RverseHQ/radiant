import ctypes
from collections.abc import Callable, Iterator
from typing import Any, NamedTuple

import pypdfium2.raw as pdfium
from pypdfium2 import PdfMatrix, PdfPage

from radiant.pdf.box import Box

type Handle = Any
"""pdfium 里的一样东西。一页上可以有上万样, 不经过 pypdfium2 的对象快三倍"""


class Group(NamedTuple):
    """一组东西可以先画好, 再整个挪到页面上, 整组变淡"""

    placement: PdfMatrix
    """从组里的坐标到页面上的"""
    is_faded: bool
    is_artifact: bool
    """文件自己说它不是正文"""


class Drawing(NamedTuple):
    """画在页面上的一样东西"""

    handle: Handle
    kind: int
    box: Box
    group: Group

    @property
    def matrix(self) -> PdfMatrix:
        """从它自己的坐标到页面上的"""

        return _matrix(self.handle).multiply(self.group.placement)


def read_drawings(page: PdfPage) -> Iterator[Drawing]:
    """按画的顺序, 组拆开"""

    return _walk(page.raw, pdfium.FPDFPage_CountObjects, pdfium.FPDFPage_GetObject, Group(PdfMatrix(), False, False), False)


def _walk(holder: Handle, count: Callable, get: Callable, group: Group, is_moved: bool) -> Iterator[Drawing]:
    edges = [ctypes.c_float() for _ in range(4)]
    to_edges = [ctypes.byref(edge) for edge in edges]
    for i in range(count(holder)):
        handle = get(holder, i)
        kind = pdfium.FPDFPageObj_GetType(handle)
        if kind == pdfium.FPDF_PAGEOBJ_FORM:
            inside = Group(
                _matrix(handle).multiply(group.placement),
                group.is_faded or bool(pdfium.FPDFPageObj_HasTransparency(handle)),
                group.is_artifact or is_artifact(handle),
            )
            yield from _walk(handle, pdfium.FPDFFormObj_CountObjects, pdfium.FPDFFormObj_GetObject, inside, True)
            continue
        pdfium.FPDFPageObj_GetBounds(handle, *to_edges)
        bounds = [edge.value for edge in edges]
        yield Drawing(handle, kind, Box(*(group.placement.on_rect(*bounds) if is_moved else bounds)), group)


def is_artifact(handle: Handle) -> bool:
    """文件自己说它不是正文, 是页眉、页脚、页码或水印"""

    for i in range(pdfium.FPDFPageObj_CountMarks(handle)):
        name, length = (pdfium.FPDF_WCHAR * 16)(), ctypes.c_ulong()
        pdfium.FPDFPageObjMark_GetName(pdfium.FPDFPageObj_GetMark(handle, i), name, ctypes.sizeof(name), length)
        if bytes(name).startswith("Artifact\0".encode("utf-16-le")):
            return True
    return False


def _matrix(handle: Handle) -> PdfMatrix:
    matrix = pdfium.FS_MATRIX()
    pdfium.FPDFPageObj_GetMatrix(handle, matrix)
    return PdfMatrix.from_raw(matrix)
