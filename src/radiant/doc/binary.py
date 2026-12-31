import struct


def number(data: bytes) -> int:
    """低位在前的整数, 空的是 0"""

    return int.from_bytes(data, "little")


def numbers(data: bytes) -> tuple[int, ...]:
    """一串四字节整数"""

    return struct.unpack_from(f"<{len(data) // 4}I", data)


def block(data: bytes, at: int = 0, unit: int = 1) -> bytes:
    """一块内容, 前面两个字节是长度, 按 unit 个字节计"""

    start = at + 2
    return data[start : start + number(data[at:start]) * unit]


def split_places(data: bytes, size: int) -> tuple[tuple[int, ...], list[bytes]]:
    """先是一串位置, 后面是相邻两个位置之间附带的内容, 每个占 size 字节"""

    count = max(len(data) - 4, 0) // (4 + size)
    head = count * 4 + 4
    return numbers(data[:head]), [data[head + n * size : head + n * size + size] for n in range(count)]
