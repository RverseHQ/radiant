import ctypes
from collections.abc import Callable
from typing import Any

import pypdfium2.raw as pdfium

type Handle = int
"""pdfium 里的一样东西的地址"""


class Fast:
    """pdfium 的函数, 东西只用地址表示。一页要问上万次, pypdfium2 每次都包成指针对象, 慢一倍"""

    def __getattr__(self, name: str) -> Callable[..., Any]:
        function = getattr(pdfium, name)
        kinds = [ctypes.c_void_p if _is_handle(kind) else kind for kind in (function.restype, *function.argtypes)]
        plain = ctypes.CFUNCTYPE(*kinds)(ctypes.cast(function, ctypes.c_void_p).value or 0)
        setattr(self, name, plain)  # 下次就不再经过这里
        return plain


def _is_handle(kind: Any) -> bool:
    """指着看不到里面的东西, 不是要写回来的数"""

    return issubclass(kind, ctypes._Pointer) and ctypes.sizeof(kind._type_) == 0


fast = Fast()
