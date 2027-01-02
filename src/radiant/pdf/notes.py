import re
from collections import Counter

from radiant.pdf.box import Box
from radiant.pdf.lines import Line
from radiant.pdf.page import Page
from radiant.pdf.tables import Item

MARK = re.compile(r"[\[〔(（]?\d{1,3}(?![\d.,．、%])|[①-⑳*＊∗†‡]")
"""注开头的记号"""


def read_separators(page: Page) -> list[Box]:
    """可能隔开正文和脚注的短横线, 在下半页, 不到半张纸宽"""

    middle = max((c.top for c in page.characters), default=0) / 2
    return [rule for rule in page.rules if rule.height < rule.width < page.width / 2 and rule.middle < middle]


def split_notes(body: list[Item], separators: list[Box]) -> tuple[list[Item], list[Item]]:
    """正文和脚注, 脚注是短横线下面比正文小的字。跨页的段落要跳过它才接得上"""

    for separator in separators:
        above = [item for item in body if item.middle > separator.middle]
        below = [item for item in body if item.middle <= separator.middle]
        sizes = Counter[float]()
        for line in above:
            if isinstance(line, Line):
                sizes[line.style.size] += len(line.text)
        usual = max(sizes, key=lambda size: sizes[size], default=0)
        is_aligned = any(abs(line.left - separator.left) < 1 for line in above)
        is_marked = len(below) > 0 and MARK.match(below[0].text) is not None
        is_small = all(isinstance(line, Line) and 0 < line.style.size < usual for line in below)
        if is_aligned and is_marked and is_small and all(line.left < separator.right for line in below):
            return above, below
    return body, []
