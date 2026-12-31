import struct
from collections.abc import Iterator

from radiant.doc.binary import number
from radiant.doc.settings import CELLS, SHORT

PLAIN, SYMBOL = 83, 74
"""清除文字格式和符号, 值后来都多了一个字节"""

NUMBER, OUTLINE = 12, 133
"""一段的编号和一节的大纲编号的写法"""

ROW, OLDER_ROW = 190, 188
"""一行各格的边与合并, 长度占两个字节, 还多算一"""

SAME = 24, 25, 65, 66, 71, 75, 83, 87, 90, 91, 92, 104, 117
"""快速保存的短代码就是从前的代码, 这些的意思一直没变"""

CODES = {code: SHORT[code] for code in SAME} | {
    2: 0x4600,
    NUMBER: 0xC63E,
    13: 0x260B,
    26: 0x8418,
    27: 0x8419,
    68: 0x6A03,
    SYMBOL: 0x6A09,
    80: 0x4A30,
    93: 0x4A4F,
    OUTLINE: 0xD202,
    143: 0x300A,
    153: 0x3014,
    ROW: CELLS,
}
"""以前设置的代码只有一个字节, 这里是对应的现在的代码, 没列的用不着"""

WIDTHS = {
    0: (83,),
    2: (2, 16, 17, 18, 19, 21, 22, 26, 27, 28, *range(30, 37), *range(38, 44), *range(45, 50), 69, 72, 80, 93, 96, 97, 99)
    + (101, 107, *range(109, 117), 121, 122, 123, 124, 140, 141, 144, 145, 148, 149, *range(154, 158), 160, 161)
    + (*range(164, 172), 182, 183, 184, 189, 195, 197, 198),
    3: (73, 95, 136, 137),
    4: (20, 70, 192, 194, 196, 200),
    5: (193, 199),
    12: (187,),
}
"""哪些设置的值占几个字节, 没列的占一个"""

SIZES = {code: size for size, codes in WIDTHS.items() for code in codes}
"""反过来, 一个设置的值占几个字节"""

COUNTED = {3, 12, 15, 23, 52, 68, 74, 81, 82, 103, 105, 106, 108, 120, 133, 191}
"""这些设置的长度写在值前面"""


def modern_settings(data: bytes, renumbered: dict[int, int] | None = None) -> bytes:
    """一串旧设置换成现在的写法, renumbered 是更早的代码和 Word 95 代码的对应"""

    settings = split(data, renumbered or {})
    return b"".join(struct.pack("<H", CODES[code]) + value for code, value in settings if code in CODES)


def split(data: bytes, renumbered: dict[int, int]) -> Iterator[tuple[int, bytes]]:
    """依次给出每个旧设置的代码, 和换成现在写法的值"""

    at = 0
    while at < len(data):
        code = renumbered.get(data[at], data[at])
        at += 1
        if code in (ROW, OLDER_ROW):
            size = number(data[at : at + 2]) - 1
            at += 2
        elif code in COUNTED:
            size = data[at]
            at += 1
        else:
            size = SIZES.get(code, 1)
        value = data[at : at + size]
        at += size

        if code == ROW:
            value = modern_row(value)
        elif code in (PLAIN, SYMBOL):
            value += b"\0"
        elif code in (NUMBER, OUTLINE):
            value = bytes([size]) + value
        yield code, value


def modern_row(data: bytes) -> bytes:
    """一行各格的边和合并, 每格附带的内容从 10 个字节变成 20 个"""

    head = 1 + (data[0] + 1) * 2
    cells = b"".join(data[at : at + 10].ljust(20, b"\0") for at in range(head, len(data), 10))
    return struct.pack("<H", head + len(cells) + 1) + data[:head] + cells
