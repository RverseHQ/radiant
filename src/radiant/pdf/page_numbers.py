import re

PAGE_NUMBER = re.compile(
    r"D(\d{1,4}|[ivx]+)D|D第?\s*\d+\s*(页|/)[\s，,/]*(共?\s*\d+\s*页?)?D|D共\s*\d+\s*页[\s，,/]*第\s*\d+\s*页D"
    r"|Dpage\s*\d+(\s*(of|/)\s*\d+)?D".replace("D", r"[\s\-—–－―·•.|︱]*"),
    re.IGNORECASE,
)
"""单独占一行的页码"""

PLAIN = re.compile(r"[\s.·•|]*(\d+|[ivx]+)[\s.·•|]*", re.IGNORECASE)
"""光是一个数, 没有横线也没说是第几页, 也许是正文"""

TOLD = re.compile(r"第\s*\d+\s*页([\s，,/]*共\s*\d+\s*页)?|page\W{0,3}\d+(\s*(of|/)\s*\d+)?", re.IGNORECASE)
"""写在别的字旁边, 自己说明了是页码的"""

NUMBER = re.compile(r"(?<!\d)\d{1,4}(?!\d)")
"""可能是页码的数"""

AROUND = re.compile(r"[\s\-—–·|︱/]*\0(\s*/\s*\d+)?[\s\-—–·|︱/]*")
"""抹掉的页码, 连同两边的横线和总页数"""


def is_page_number(text: str) -> bool:
    return PAGE_NUMBER.fullmatch(text) is not None


def without_told(text: str) -> str:
    """去掉自己说明了的页码"""

    return TOLD.sub("", text).strip()


def mask(text: str) -> str:
    """抹掉所有的数"""

    return NUMBER.sub("\0", text)


def counting(text: str, other: str, pages: int) -> int | None:
    """隔了几页的两行字, 第几个数差的正好是隔的页数, 别的都相同"""

    if mask(text) != mask(other) or PLAIN.fullmatch(text):
        return None
    pairs = enumerate(zip(NUMBER.findall(text), NUMBER.findall(other), strict=True))
    changed = [(i, int(its) - int(some)) for i, (some, its) in pairs if some != its]
    return changed[0][0] if len(changed) == 1 and changed[0][1] == pages else None


def without_number(text: str, place: int) -> str:
    """去掉第几个数, 它是页码"""

    number = list(NUMBER.finditer(text))[place]
    return AROUND.sub(" ", text[: number.start()] + "\0" + text[number.end() :]).strip()
