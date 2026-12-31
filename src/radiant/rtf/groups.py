import re
from collections.abc import Iterator
from typing import NamedTuple

from radiant.errors import DamagedError

TOKEN = (
    rb"\{(?=[\r\n]*(\\\*)?[\r\n]*(?:\\([a-zA-Z]+))?)"  # 组的开头, 往后看一眼有没有星号和它的名字
    rb"|(\})"
    rb"|((?:\\[a-zA-Z]++(?:-?\d++)? ?[\r\n]*+)++)"
    rb"|((?:%b(?:\\'[0-9a-fA-F]{2})++|\\[\\{}])++)"
    rb"|\\([^a-zA-Z])"
)
"""一个记号: 组的开头或结尾, 连着的几个控制字, 文字, 或反斜杠带一个符号"""

TOKENS = re.compile(TOKEN % rb"[^\\{}]++|", re.DOTALL)
DOUBLE_BYTE_TOKENS = re.compile(TOKEN % rb"[^\\{}\x81-\xfe]++|[\x81-\xfe][\x40-\xfe]|[\x81-\xfe]|", re.DOTALL)
"""直接写着双字节的字的文件用后一种, 花括号和反斜杠可能是一个字的后一半"""

DOUBLE_BYTE = re.compile(rb"\\(?:ansicpg(?:932|936|949|950)|fcharset(?:128|129|134|136))\b")
"""文件里有双字节的字"""

WORD = re.compile(rb"\\([a-zA-Z]+)(-?\d+)?")
"""一个控制字和它的参数"""

ESCAPES = re.compile(rb"(?:\\'[0-9a-fA-F]{2})+|\\[\\{}]|[\r\n]+")
"""文字里的转义: 写成十六进制的字节, 花括号和反斜杠。换行只是为了好看"""

ESCAPED = re.compile(rb"\\[\\{}]")
"""不是组的边界的花括号, 和让人误会的反斜杠"""

PICTURE_DATA = re.compile(rb"(?:^|[\s}])[0-9a-fA-F][0-9a-fA-F\s]*$")
"""图片组的末尾是十六进制的数据, 没有的话只是一条横线之类的占位"""

BINARY = re.compile(rb"\\bin(\d+) ?")
"""后面跟着这么多字节的原始数据"""

SKIPPED = {
    *("pict", "colortbl", "info", "filetbl", "nonshppict", "listtext", "pntext", "nonesttables", "shprslt", "mmathPict"),
    *("xe", "tc", "tcn", "rxe", "txe", "ftnsep", "ftnsepc", "ftncn", "aftnsep", "aftnsepc", "aftncn"),
    *("mmathPr", "mctrlPr", "maccPr", "mbarPr", "mboxPr", "mborderBoxPr", "mdPr", "meqArrPr", "mfPr", "mfuncPr", "mgroupChrPr"),
    *("mlimLowPr", "mlimUppPr", "mmPr", "mnaryPr", "mphantPr", "mradPr", "msPrePr", "msSubPr", "msSubSupPr", "msSupPr"),
}
"""里面没有人看得见的字的组, 图片只看有没有"""

IGNORED = {
    *(b"fcs", b"fs", b"afs", b"insrsid", b"cf", b"lang", b"langfe", b"kerning", b"brdrs", b"brdrw", b"brdrcf", b"li", b"lin"),
    *(
        b"ri",
        b"rin",
        b"fi",
        b"faauto",
        b"aspalpha",
        b"aspnum",
        b"wrapdefault",
        b"adjustright",
        b"nowidctlpar",
        b"sl",
        b"slmult",
    ),
    *(b"revauth", b"revdttm", b"revauthdel", b"revdttmdel"),
}
"""最常见的只管样子的控制字, 早扔掉快一些"""

STARRED = {
    *("listtable", "listoverridetable", "nesttableprops", "fldinst", "formfield", "atnauthor", "annotation", "pn", "ud"),
    *("shppict", "shpinst", "do", "moMath", "moMathPara", "footnote"),
}
"""带星号的组是后来的版本加的, 看不懂就该整组跳过。这些看得懂"""


class Word(NamedTuple):
    """一个控制字"""

    name: str
    number: int | None


class Group(list["Word | bytes | Group"]):
    """一对花括号里的东西, 依次是控制字, 文字和更里面的组"""

    def __init__(self, name: str) -> None:
        self.name = name
        """第一个控制字, 它说明这一组是什么"""


def parse(data: bytes) -> Group:
    """把 RTF 按花括号读成一层套一层的组, 返回最外面的一组"""

    data = without_binary(data)
    outside = Group("")
    groups = [outside]
    known: dict[bytes, list[Word]] = {}
    pattern = DOUBLE_BYTE_TOKENS if DOUBLE_BYTE.search(data) else TOKENS
    tokens = pattern.finditer(data)
    while token := next(tokens, None):
        inside = groups[-1]
        match token.lastindex:
            case 3:
                groups.pop()
                if len(groups) == 1:  # 后面的不算
                    return inside
            case 4:
                if token[4] not in known:
                    known[token[4]] = list(read_words(token[4]))
                inside += known[token[4]]
            case 5:
                inside.append(ESCAPES.sub(unescape, token[5]))
            case 6:
                inside.append(Word(token[6].decode("latin-1"), None))
            case _:
                group = Group((token[2] or b"").decode())
                inside.append(group)
                if group.name in SKIPPED or token[1] and group.name not in STARRED:
                    end = end_of_group(data, token.end())
                    if group.name == "pict" and PICTURE_DATA.search(data[max(token.end(), end - 65) : end - 1]):
                        group.append(Word("data", None))
                    tokens = pattern.finditer(data, end)
                else:
                    groups.append(group)
    raise DamagedError("文件不完整")  # Word 也不打开


def read_words(data: bytes) -> Iterator[Word]:
    """连着的几个控制字。字体给每种文字各写一遍, 占了大半, 这里只留现在的字用的和西文字用的"""

    script = b""
    for name, number in WORD.findall(data):
        match name:
            case b"loch" | b"hich" | b"dbch" | b"rtlch" | b"ltrch":
                script = name
                continue
            case b"af" if script == b"loch":
                name = b"western_font"
            case b"af":
                continue
            case b"f" if script in (b"hich", b"dbch"):
                name = b"font"
        if name not in IGNORED:
            yield Word(name.decode(), int(number) if number else None)


def children(group: Group, name: str) -> list[Group]:
    """直接在里面的某一种组"""

    return [item for item in group if isinstance(item, Group) and item.name == name]


def numbers(group: Group) -> dict[str, int]:
    """直接在里面的控制字和参数"""

    return {item.name: 1 if item.number is None else item.number for item in group if isinstance(item, Word)}


def plain(group: Group, codec: str) -> str:
    """组里的字, 不管样子"""

    text, fallback, skipping = "", 1, 0
    for item in group:
        if isinstance(item, bytes):
            text += item[skipping:].decode(codec, "replace")
            skipping = 0
        elif isinstance(item, Group):
            text += plain(item, codec)
        elif item.name == "uc":
            fallback = item.number or 0
        elif item.name == "u":
            text += chr((item.number or 0) & 0xFFFF)
            skipping = fallback
    return text


def unescape(match: re.Match[bytes]) -> bytes:
    """转义写回原来的字节"""

    text = match[0]
    if text.startswith(b"\\'"):
        return bytes.fromhex(text.replace(b"\\'", b"").decode())
    return text[1:] if text.startswith(b"\\") else b""


def end_of_group(data: bytes, at: int) -> int:
    """现在所在的组到哪里结束。图片动辄几兆, 直接找花括号比切词快几十倍"""

    depth = 1
    while depth:
        end = data.find(b"}", at)
        if end < 0:
            return len(data)
        inside = ESCAPED.sub(b"", data[at:end])
        depth += inside.count(b"{") - (not inside.endswith(b"\\"))
        at = end + 1
    return at


def without_binary(data: bytes) -> bytes:
    """直接写进来的原始数据里什么字节都有, 会被误认成花括号, 换成十六进制的两个零"""

    pieces = []
    at = 0
    while found := BINARY.search(data, at):
        pieces.append(data[at : found.start()] + b" ")
        at = found.end() + int(found[1])
    return b"00".join(pieces) + data[at:]
