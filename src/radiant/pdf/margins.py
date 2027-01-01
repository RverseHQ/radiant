import re
from collections.abc import Iterable
from dataclasses import replace

from radiant.markdown import IMAGE
from radiant.pdf.lines import PAGE_NUMBER, Line
from radiant.pdf.tables import Item, Table

RUNNING = re.compile(r"[\s\-—–·|︱/]*(第|page)?\s*\0\s*(页|/|of)?\s*(共?\s*\d+\s*页?)?[\s\-—–·|︱/]*", re.IGNORECASE)
"""和别的字写在同一行的页码, \\0 代表每页加一的那个数"""

PLAIN = re.compile(r"[\s.·•|]*(\d+|[ivx]+)[\s.·•|]*", re.IGNORECASE)
"""光是一个数, 没有横线也没说是第几页, 也许是正文"""

TOLD = re.compile(r"(第|page)\s*\0|\0\s*页", re.IGNORECASE)
"""说明了是页码。每页开头的“附件1”“附件2”和“方案1/2”也会跟着页数增加, 所以页眉里要这样才算, 页脚里不用"""

NUMBER = re.compile(r"(?<!\d)(\d{1,4})(?!\d)")
"""页码最多四位"""

SAME = 0.5
"""页眉每页都印在同一个地方, 分毫不差"""


class Margins:
    """页眉页脚: 从纸边往里数, 前后页的同一个位置也有的行, 或者文件自己说不是正文的"""

    def __init__(self, pages: list[list[Item]], is_tagged: bool) -> None:
        self.pages = pages
        self.is_tagged = is_tagged
        """文件标明了哪些是正文, 就不用猜。样表每页底下的落款也重复, 猜会猜错"""
        self.written: set[object] = set()
        self.headers: set[tuple[str, int]] = set()
        """写过的页眉在多高的地方"""

    def split(self, page: list[Item]) -> tuple[list[Item], list[Item], list[Item]]:
        """页眉、正文、页脚, 前面写过的页眉页脚不再写, 页码不写"""

        numbers = self.page_numbers(page)
        top = self.count_margin(page, range(len(page)), numbers)
        # 页眉可以是表格, 页脚不会: 前后两页底部一样的表多半是空白的样表
        below = [i for i in range(top, len(page)) if not any(isinstance(item, Table) for item in page[i:])]
        bottom = len(page) - self.count_margin(page, reversed(below), numbers, is_footer=True)

        header, body, footer = ([i for i in part if i not in numbers] for part in (range(top), [], range(bottom, len(page))))
        if top == bottom:  # 整页都和前后页一样, 比如每页一张扫描图, 那就是正文
            body = [i for i in header + footer if not _is_artifact(page[i])]
            header, footer = [i for i in header if i not in body], [i for i in footer if i not in body]
        self.headers |= {(page[i].text, round(page[i].middle)) for i in header if page[i].text != IMAGE}
        return (
            self.unwritten(self.without_number(page[i]) for i in header),
            [page[i] for i in body] or page[top:bottom],
            self.unwritten(self.without_number(page[i]) for i in footer),
        )

    def count_margin(self, page: list[Item], order: Iterable[int], numbers: dict[int, int], is_footer: bool = False) -> int:
        """从纸边数起有几行页眉页脚, 页码只会有一个"""

        number, count = None, 0
        for i in order:
            if i in numbers and number in (None, numbers[i]):
                number = numbers[i]
            elif not self.is_margin(page[i], is_footer):
                break
            count += 1
        return count

    def is_margin(self, line: Item, is_footer: bool) -> bool:
        if self.is_tagged or _is_artifact(line):
            return _is_artifact(line)
        # 换了一节, 左右的边距不同了, 页眉的高低和写的还是一样
        if not is_footer and isinstance(line, Line) and (line.text, round(line.middle)) in self.headers:
            return True
        return any("\0" not in text or is_footer or TOLD.search(text) for text in self.repeats(line))

    def repeats(self, line: Item) -> list[str]:
        """前后页的同一个位置写着同样的字, 每页加一的数换成 \\0"""

        found = [_matched(line, other) for page in self.nearby(line) for other in page if _is_level(line, other)]
        return [text for text in found if text is not None]

    def without_number(self, line: Item) -> Item:
        """去掉写在同一行的页码"""

        text = next((text for text in self.repeats(line) if "\0" in text), None)
        return replace(line, text=RUNNING.sub("", text)) if text and isinstance(line, Line) else line

    def page_numbers(self, page: list[Item]) -> dict[int, int]:
        """哪些行是页码, 折成两行的后一行指向前一行"""

        numbers = {i: i for i, line in enumerate(page) if line.is_page_number and self.is_proven(line)}
        for i, line in enumerate(page[1:], 1):
            if i not in numbers and isinstance(line, Line) and PAGE_NUMBER.fullmatch(page[i - 1].text + line.text):
                numbers |= {i - 1: i - 1, i: i - 1}
        return numbers

    def is_proven(self, line: Item) -> bool:
        """光是一个数的, 要前后页的同一个地方也是, 或者正好是第几页"""

        if not PLAIN.fullmatch(line.text) or _is_artifact(line) or line.text.strip(" .·•|") == str(line.page):
            return True
        return any(other.is_page_number and _is_level(line, other) for page in self.nearby(line) for other in page)

    def nearby(self, line: Item) -> list[list[Item]]:
        """前后各两页, 单双页的页眉页脚可以不同"""

        return self.pages[max(line.page - 3, 0) : line.page - 1] + self.pages[line.page : line.page + 2]

    def unwritten(self, lines: Iterable[Item]) -> list[Item]:
        """去掉前面写过的"""

        fresh = []
        for line in lines:
            content = line.content if isinstance(line, Line) and line.text == IMAGE else line.text
            if content not in self.written:
                self.written.add(content)
                fresh.append(line)
        return fresh


def _is_artifact(item: Item) -> bool:
    return all(line.style.artifact for line in (item.lines if isinstance(item, Table) else [item]))


def _is_level(line: Item, other: Item) -> bool:
    """左边、右边或者正中对齐的同一个高度"""

    left, right = line.left - other.left, line.right - other.right
    return abs(line.middle - other.middle) < SAME and min(abs(left), abs(right), abs(left + right) / 2) < SAME


def _matched(line: Item, other: Item) -> str | None:
    """两页上的同一行, 每页加一的数换成 \\0, 有别的不同就没有"""

    if isinstance(line, Line) and isinstance(other, Line) and line.content != other.content:  # 不是同一张图
        return None
    parts = re.split(NUMBER, line.text)
    others = re.split(NUMBER, other.text)
    if len(parts) != len(others):
        return None
    for i, (part, its) in enumerate(zip(parts, others, strict=True)):
        if part == its:
            continue
        if not i % 2 or int(part) - int(its) != line.page - other.page:
            return None
        parts[i] = "\0"
    return "".join(parts)
