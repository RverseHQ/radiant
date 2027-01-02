import re

LEFTWARD = r"\u0590-\u08ff\ufb1d-\ufdff\ufe70-\ufefc"
"""希伯来文和阿拉伯文这些从右往左写的字"""

FACING = str.maketrans("()[]{}<>«»", ")(][}{><»«")
"""左右相对的括号"""


def in_reading_order(text: str) -> str:
    """从右往左写的字倒过来才是读的顺序, 括号也跟着换方向, 夹着的数字和西文还是从左往右"""

    leftward = len(re.findall(f"[{LEFTWARD}]", text))
    if not leftward:
        return text
    if leftward * 2 <= sum(map(str.isalpha, text)):  # 西文里夹着几个词
        return re.sub(rf"[{LEFTWARD}](?:[\s{LEFTWARD}]*[{LEFTWARD}])?", flip, text)
    return re.sub(rf"[^\W{LEFTWARD}](?:[^{LEFTWARD}]*[^\W{LEFTWARD}])?", flip, text[::-1].translate(FACING))


def flip(part: re.Match[str]) -> str:
    return part[0][::-1].translate(FACING)
