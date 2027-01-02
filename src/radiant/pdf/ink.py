import ctypes
from typing import NamedTuple

from radiant.pdf.drawings import Drawing
from radiant.pdf.fast import fast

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


def read_ink(drawing: Drawing) -> Ink:
    """填的颜色, 一组东西可以整组变淡"""

    red, green, blue, opacity = (ctypes.c_uint() for _ in range(4))
    fast.FPDFPageObj_GetFillColor(drawing.handle, red, green, blue, opacity)
    most = 254 if drawing.group.is_translucent else 255
    return Ink(red.value, green.value, blue.value, min(opacity.value, most))
