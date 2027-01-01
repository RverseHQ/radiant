import re

from radiant.errors import DamagedError

BR, IMAGE, STRIKE, STRIKE_END, NOTE = "\x01", "\x02", "\x03", "\x04", "\x05"
"""标记的占位符。XML 里不可能出现这些字符, 所以能和原文分开转义, 最后才换成 Markdown"""

MARKUP = str.maketrans({BR: "<br>", IMAGE: "![图片]", STRIKE: "~~", STRIKE_END: "~~", NOTE: "[^"})
"""占位符对应的 Markdown"""

INLINE_MARKUP = re.compile(
    r"\\(?=[!-/:-@\[-`{-~])|`|\*(?<=\S\*)|\*(?=\S)|~(?<=\S~)|~(?=\S)|_(?<![^\W_]_)_*|__*(?![^\W_])"
    r"|<(?=[a-zA-Z/!?])|&(?=#?\w+;)|\](?=[(:])"
)
"""原文里会被读成行内标记的字。每一种都以固定的字开头, re 才能直接跳到那里, 快四倍"""

BLANK = rf"[\s{BR}]"
STRUCK = re.compile(rf"{STRIKE}({BLANK}*+)((?:[^\s{BR}{STRIKE_END}]++|{BLANK}++(?!{STRIKE_END}))*+)({BLANK}*+){STRIKE_END}")
"""一截作废的字, 和它首尾的空白"""

LINE_MARKUP = re.compile(r"(?:#{1,6}(?=\s|$)|>|[-+*](?=\s|$)|-(?=-+$))")
"""原文里在行首会被读成标题、引用、列表或分隔线的字"""


MOST_CELLS = 20_000_000
"""一张表格最多这么多格, 空的也算。正常的表格远远用不到, 而几个字节就能说出有十亿列"""


def strike_out(text: str) -> str:
    """标成作废"""

    return STRIKE + text + STRIKE_END


def capitals(text: str) -> str:
    """全部大写的样子, Word 不动 ß, Python 会改成 SS"""

    return "ß".join(part.upper() for part in text.split("ß"))


def inline(text: str) -> str:
    """带占位符的原文写成 Markdown, 去掉首尾的空白"""

    if STRIKE in text:
        text = text.replace(STRIKE_END + STRIKE, "")
        # ~~ 紧挨着空白就不生效, 所以把空白挪到外面
        text = STRUCK.sub(rf"\1{STRIKE}\2{STRIKE_END}\3", text)
        text = text.replace(STRIKE + STRIKE_END, "")
    text = text.strip(" \t\u3000\xa0" + BR)
    text = INLINE_MARKUP.sub(escape, text)
    return text if text.isprintable() else text.translate(MARKUP)


def escape_start(line: str) -> str:
    """转义行首的标记"""

    markup = LINE_MARKUP.match(line)
    return escape(markup) + line[markup.end() :] if markup else line


def check_size(rows: int, columns: int) -> None:
    """表格大得离谱就不读了"""

    if rows * columns > MOST_CELLS:
        raise DamagedError("表格太大")


def write_table(rows: list[list[str]]) -> str:
    """Markdown 表格, 第一行当表头, 短的行用空格子补齐"""

    width = max(len(row) for row in rows)
    check_size(len(rows), width)
    lines = []
    for row in rows:
        cells = [cell.replace("|", "\\|") for cell in row] + [""] * (width - len(row))
        lines.append(f"| {' | '.join(cells)} |")
    lines.insert(1, "|" + " --- |" * width)
    return "\n".join(lines)


def escape(match: re.Match[str]) -> str:
    return "".join(f"\\{character}" for character in match[0])
