import re

BR, IMAGE, STRIKE, UNSTRIKE, NOTE = "\x01\x02\x03\x04\x05"
"""标记的占位符。XML 里不可能出现这些字符, 所以能和原文分开, 最后才换成 Markdown"""

MARKS = str.maketrans({BR: "<br>", IMAGE: "![图片]", STRIKE: "~~", UNSTRIKE: "~~", NOTE: "[^"})
"""占位符对应的 Markdown"""

INLINE = re.compile(
    r"\\(?=[!-/:-@\[-`{-~])|`|(?<=\S)[*~]|[*~](?=\S)|(?<![^\W_])_+|_+(?![^\W_])"
    r"|<(?=[a-zA-Z/!?])|&(?=#?\w+;)|!(?=\[)|\[(?=\^)|\](?=[(:])"
)
"""原文里会被读成行内标记的字"""

LINE_START = re.compile(r"#{1,6}(?=\s|$)|>|[-+*](?=\s|$)|-(?=-+$)")
"""原文里在行首会被读成标题、引用、列表或分隔线的字"""


def _escape(match: re.Match[str]) -> str:
    return "".join("\\" + c for c in match[0])


def struck(text: str) -> str:
    return STRIKE + text + UNSTRIKE


def inline(text: str) -> str:
    """一段原文写成 Markdown, 去掉首尾的空白"""

    text = text.replace(UNSTRIKE + STRIKE, "")
    # ~~ 里侧不能是空白
    text = re.sub(f"{STRIKE}([\\s{BR}]*)(.*?)([\\s{BR}]*){UNSTRIKE}", rf"\1{STRIKE}\2{UNSTRIKE}\3", text)
    text = text.replace(STRIKE + UNSTRIKE, "").strip(" \t\u3000\xa0" + BR)
    return INLINE.sub(_escape, text).translate(MARKS)


def line_start(text: str) -> str:
    match = LINE_START.match(text)
    return _escape(match) + text[match.end() :] if match else text


def table(rows: list[list[str]]) -> str:
    """Markdown 表格, 第一行当表头"""

    width = max(map(len, rows))
    lines = ["| " + " | ".join(cell.replace("|", "\\|") for cell in row + [""] * (width - len(row))) + " |" for row in rows]
    return "\n".join([lines[0], "|" + " --- |" * width, *lines[1:]])
