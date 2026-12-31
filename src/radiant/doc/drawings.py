import struct
from collections.abc import Iterator

from radiant.doc.binary import number

GROUP, SHAPE = 0xF003, 0xF004
"""一组形状, 一个形状"""

IDENTITY, OPTIONS, TEXTBOX, EXTENT = 0xF00A, 0xF00B, 0xF00D, 0xF00F
"""形状里的四种记录: 编号, 样子, 文本框, 在一组里的位置"""

PICTURES = 0x104, 0x106, 0xC0
"""样子里指明图片, 链接到的图片文件, 和艺术字的几项。0x105 是图片的名字, 光有名字没有图"""

VISIBILITY, HIDDEN = 0x3BF, 0x20002
"""样子里说明藏不藏的一项, 和藏起来时的两位"""

PICTURE = 0
"""图形里的图片或艺术字, 文本框从 1 开始编号"""

SHAPE_FORMAT = 0x64
"""行内的东西存成一个形状, 其他格式的都是图片"""


def records(data: bytes) -> Iterator[tuple[int, int, bytes]]:
    """依次给出一条条记录: 种类, 项数, 内容。成组的内容还是记录"""

    at = 0
    while at + 8 <= len(data):
        count, kind, size = struct.unpack_from("<2HI", data, at)
        yield kind, count >> 4, data[at + 8 : at + 8 + size]
        at += 8 + size


def is_dot(place: bytes) -> bool:
    """小得只是一个点, 看不见, 电子印章用这种文本框存数据。place 依次是左上右下"""

    left, top, right, bottom = struct.unpack_from("<4i", place)
    return right - left <= 1 and bottom - top <= 1


def shapes(data: bytes) -> Iterator[tuple[int, list[int] | None]]:
    """里面的一个个或一组组形状: 编号, 里面的图片和文本框, 看不见的是 None"""

    for kind, _, content in records(data):
        if kind == GROUP:  # 一组的编号和藏没藏写在它的第一个形状上
            members = list(shapes(content))
            name, own = members[0]
            yield name, None if own is None else [thing for _, things in members for thing in things or ()]
        elif kind == SHAPE:
            yield shape(content)


def shape(data: bytes) -> tuple[int, list[int] | None]:
    """一个形状"""

    name, things, is_seen = 0, [], True
    for kind, count, content in records(data):
        if kind == IDENTITY:
            name = number(content[:4])
        elif kind == EXTENT:
            is_seen = is_seen and not is_dot(content)
        elif kind == OPTIONS:
            look = dict(struct.unpack_from("<HI", content, n * 6) for n in range(count))
            if any(code & 0x3FFF in PICTURES for code in look):
                things.append(PICTURE)
            is_seen = is_seen and look.get(VISIBILITY, 0) & HIDDEN != HIDDEN
        elif kind == TEXTBOX and not number(content[:2]):  # 不是 0 的是接着上一个框往下写
            things.append(number(content[2:4]))
    return name, things if is_seen else None


def drawings(data: bytes) -> dict[int, list[int]]:
    """正文和页眉页脚里的全部图形"""

    found = {}
    at = 8 + number(data[4:8])
    while at < len(data):  # 两处各一张画布, 前面有一个字节说明是哪一处
        size = number(data[at + 5 : at + 9])
        for kind, _, content in records(data[at + 9 : at + 9 + size]):
            if kind == GROUP:
                found |= {name: things or [] for name, things in shapes(content)}
        at += 9 + size
    return found


def is_picture(data: bytes) -> bool:
    """行内的东西是不是图片, 也可能只是给浮动图形占位的空形状。开头是尺寸和格式"""

    head, format = struct.unpack_from("<2H", data, 4)
    return format != SHAPE_FORMAT or any(things for _, things in shapes(data[head:]))
