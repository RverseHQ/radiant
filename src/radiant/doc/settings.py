import struct
from collections.abc import Iterator
from typing import Any

from radiant.doc.binary import block, number

type Settings = dict[str, Any]
"""一串设置, 值是数, 只有 RAW 里的是字节"""

NAMES = {
    0x0800: "deleted",
    0x0801: "added",
    0x0806: "is_field_data",
    0x080A: "is_object",
    0x0837: "strike",
    0x083A: "smallCaps",
    0x083B: "caps",
    0x083C: "vanish",
    0x0855: "is_special",
    0x2A33: "plain",
    0x2A48: "vertAlign",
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
    0x3014: "margin_kinds",
    0x260B: "old_level",
    0xC63E: "old_number",
    0xD202: "old_outline",
    0x3615: "fits_content",
    0x563A: "table_style",
    0x940E: "x",
    0x940F: "y",
    0xD608: "cells",
}
"""影响读出什么的设置, 依次是文字, 段落, 节和表格的, docx 里有的就叫一样的名字"""

SHORT = {
    0x0C: 0x260A,
    0x18: 0x2416,
    0x19: 0x2417,
    0x41: 0x0800,
    0x42: 0x0801,
    0x47: 0x0806,
    0x4B: 0x080A,
    0x53: 0x2A33,
    0x57: 0x0837,
    0x5A: 0x083A,
    0x5B: 0x083B,
    0x5C: 0x083C,
    0x68: 0x2A48,
    0x73: 0x2A53,
    0x75: 0x0855,
    0x78: 0x2640,
}
"""快速保存时只改了一个设置, 就用七位的短代码写, 这里是对应的完整代码"""

RAW = "cells", "old_number", "old_outline"
"""这几个设置的值不是一个数"""

STYLE = b"\x00\x46"
"""段落样式的代码"""

SWITCHES = "strike", "dstrike", "vanish", "caps", "smallCaps"
"""样式里也能设的开关"""

SAME_AS_STYLE, OPPOSITE_TO_STYLE = 0x80, 0x81
"""开关和修订标记除了开和关, 还可以跟着样式走"""

CLEARED = {
    "pStyle": ("outlineLvl", "numId", "ilvl"),
    "rStyle": ("font", "vertAlign", *SWITCHES),
    "plain": ("rStyle", "font", "vertAlign", *SWITCHES),
}
"""换段落样式或文字样式, 或者清除文字格式时, 前面写的这些作废"""

SIZES = 1, 1, 2, 4, 2, 2, 0, 3
"""值占几个字节, 由代码的最高三位决定, 0 是长度写在值前面"""

CELLS = 0xD608
"""一行各格的边和合并, 只有它的长度占两个字节, 还多算一"""

ELSEWHERE = 0x6646, 0x6A1E
"""段落和文字的设置太长时放在数据流里, 这里的值是位置。后一个规范里没写"""


def read_settings(data: bytes, elsewhere: bytes = b"") -> Settings:
    """读一串设置, 后写的盖掉先写的, elsewhere 是数据流"""

    found: Settings = {}
    for name, value in split(data, elsewhere):
        for cleared in CLEARED.get(name, ()):
            found.pop(cleared, None)
        found[name] = value if name in RAW else number(value)
        if name == "deeper":  # 比原来深几层, 离开表格是负数
            found["depth"] = found.get("depth", found.get("in_table", 0)) + found.pop(name)
        if found.get(name) == SAME_AS_STYLE and name in (*SWITCHES, "deleted", "added"):
            del found[name]
    return found


def lengthen(change: int) -> bytes:
    """短代码写的一个设置, 改成平常的写法。最低位是 0, 接着七位是代码, 再八位是值"""

    code = SHORT.get(change >> 1 & 0x7F)
    return struct.pack("<HB", code, change >> 8) if code else b""


def split(data: bytes, elsewhere: bytes) -> Iterator[tuple[str, bytes]]:
    """依次给出每个要看的设置的名字和值"""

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
        start = at
        at += size
        if code in NAMES:
            yield NAMES[code], data[start:at]
        elif code in ELSEWHERE:
            yield from split(block(elsewhere, number(data[start:at])), elsewhere)
