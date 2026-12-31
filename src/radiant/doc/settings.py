from collections.abc import Iterator
from typing import Any

from radiant.doc.binary import block, number

type Settings = dict[str, Any]
"""一串设置, 值是数, 只有 cells 是字节"""

NAMES = {
    0x0800: "deleted",
    0x0801: "added",
    0x0806: "is_field_data",
    0x080A: "is_object",
    0x0837: "strike",
    0x0855: "is_special",
    0x083C: "vanish",
    0x2A53: "dstrike",
    0x4A30: "rStyle",
    0x4A4F: "font",
    0x6A03: "data",
    0x6A09: "symbol",
    0x2416: "in_table",
    0x2417: "ends_row",
    0x244B: "ends_inner_cell",
    0x244C: "ends_inner_row",
    0x260A: "ilvl",
    0x2640: "outlineLvl",
    0x4600: "pStyle",
    0x460B: "numId",
    0x8418: "frame_x",
    0x8419: "frame_y",
    0x6649: "depth",
    0x664A: "deeper",
    0x300A: "titlePg",
    0x3615: "fits_content",
    0x563A: "table_style",
    0x940E: "x",
    0x940F: "y",
    0xD608: "cells",
}
"""影响读出什么的设置, 依次是文字, 段落, 节和表格的, docx 里有的就叫一样的名字"""

STYLE = b"\x00\x46"
"""段落样式的代码"""

SWITCHES = "strike", "dstrike", "vanish"
"""样式里也能设的开关"""

SAME_AS_STYLE, OPPOSITE_TO_STYLE = 0x80, 0x81
"""开关和修订标记除了开和关, 还可以跟着样式走"""

CLEARED = {"pStyle": ("outlineLvl", "numId", "ilvl"), "rStyle": ("font", *SWITCHES)}
"""换段落样式或文字样式时, 前面写的这些作废, 那是修订前的"""

SIZES = 1, 1, 2, 4, 2, 2, 0, 3
"""值占几个字节, 由代码的最高三位决定, 0 是长度写在值前面"""

CELLS = 0xD608
"""一行各格的边和合并, 只有它的长度占两个字节, 还多算一"""

ELSEWHERE = 0x6646, 0x6A1E
"""段落和文字的设置太长时放在数据流里, 这里的值是位置。后一个规范里没写"""


def read_settings(data: bytes, elsewhere: bytes = b"") -> Settings:
    """读一串设置, 后写的盖掉先写的, elsewhere 是数据流"""

    found: Settings = {}
    for code, value in split(data, elsewhere):
        name = NAMES.get(code)
        if not name:
            continue
        for cleared in CLEARED.get(name, ()):
            found.pop(cleared, None)
        found[name] = value if name == "cells" else number(value)
        if name == "deeper":  # 比原来深几层, 离开表格是负数
            found["depth"] = found.get("depth", found.get("in_table", 0)) + found.pop(name)
        if found.get(name) == SAME_AS_STYLE and name in (*SWITCHES, "deleted", "added"):
            del found[name]
    return found


def split(data: bytes, elsewhere: bytes) -> Iterator[tuple[int, bytes]]:
    """依次给出每个设置的代码和值"""

    at = 0
    while at + 2 < len(data):
        code = data[at] | data[at + 1] << 8
        at += 2
        size = SIZES[code >> 13]
        if code == CELLS:
            size = number(data[at : at + 2]) - 1
            at += 2
        elif not size:
            size = data[at]
            at += 1
        value = data[at : at + size]
        at += size
        if code in ELSEWHERE:
            yield from split(block(elsewhere, number(value)), elsewhere)
        else:
            yield code, value
