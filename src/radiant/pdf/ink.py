import ctypes
from typing import NamedTuple

import pypdfium2.raw as pdfium
from pypdfium2 import PdfObject

WHITE = 250
"""红绿蓝都有这么亮, 在白纸上就看不出来"""

PALE = 128
"""比这亮的是浅色, 黑是 0, 白是 255"""


class Ink(NamedTuple):
    """画一样东西用的墨"""

    red: int
    green: int
    blue: int
    opacity: int

    @property
    def is_white(self) -> bool:
        return min(self.red, self.green, self.blue) >= WHITE

    @property
    def is_pale(self) -> bool:
        """浅灰浅红这些, 白的不算"""

        return not self.is_white and self.red * 0.3 + self.green * 0.59 + self.blue * 0.11 >= PALE

    @property
    def is_translucent(self) -> bool:
        return 0 < self.opacity < 255


BLACK = Ink(0, 0, 0, 255)
"""没说用什么墨就是黑的"""


def read_ink(drawing: PdfObject) -> Ink:
    """填的颜色, 一组东西可以整组变淡"""

    red, green, blue, opacity = (ctypes.c_uint() for _ in range(4))
    pdfium.FPDFPageObj_GetFillColor(drawing, red, green, blue, opacity)
    ink = Ink(red.value, green.value, blue.value, opacity.value)
    return ink._replace(opacity=min(ink.opacity, 254)) if _is_faded(drawing) else ink


def is_artifact(drawing: PdfObject | None) -> bool:
    """文件自己说它不是正文, 是页眉、页脚、页码或水印"""

    name, length = (pdfium.FPDF_WCHAR * 16)(), ctypes.c_ulong()
    while drawing:
        for i in range(pdfium.FPDFPageObj_CountMarks(drawing)):
            pdfium.FPDFPageObjMark_GetName(pdfium.FPDFPageObj_GetMark(drawing, i), name, ctypes.sizeof(name), length)
            if bytes(name).startswith("Artifact\0".encode("utf-16-le")):
                return True
        drawing = drawing.container
    return False


def _is_faded(drawing: PdfObject) -> bool:
    while drawing.container:
        drawing = drawing.container
        if pdfium.FPDFPageObj_HasTransparency(drawing):
            return True
    return False
