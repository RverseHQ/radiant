from collections.abc import Iterable
from dataclasses import replace

from radiant.markdown import IMAGE
from radiant.pdf.lines import Line
from radiant.pdf.page_numbers import PLAIN, counting, is_page_number, mask, without_number, without_told
from radiant.pdf.tables import Item, Table, lines_in

SAME = 0.5
"""页眉每页都印在同一个地方, 分毫不差"""


class Margins:
    """页眉页脚: 从纸边往里数, 前后页的同一个位置也有的行, 或者文件自己说不是正文的"""

    def __init__(self, pages: list[list[Item]], is_tagged: bool) -> None:
        self.pages = pages
        self.is_tagged = is_tagged
        """文件标明了哪些是正文, 就不用猜。样表每页底下的落款也重复, 猜会猜错"""
        self.numbered: dict[str, int] = {}
        """夹着页码的页脚 -> 第几个数是页码, 别的数也抹掉, 因为左右页和横着的页上印的地方不同, 只能靠字来认"""
        for page in pages:
            for i, line in enumerate(page):
                if i >= len(page) - 2 or is_artifact(line):
                    places = [counting(line.text, other.text, other.page - line.page) for other in self.nearby(line)]
                    self.numbered |= {mask(line.text): place for place in places if place is not None}
        self.headers: set[tuple[str, int]] = set()
        """写过的页眉在多高的地方"""
        self.written: set[object] = set()

    def split(self, page: list[Item]) -> tuple[list[Item], list[Item], list[Item]]:
        """页眉、正文、页脚, 前面写过的页眉页脚不再写, 页码不写"""

        numbers = {i for i, line in enumerate(page) if is_page_number(line.text) and self.is_proven(line)}
        header = self.read_margin(page, range(len(page)), numbers, is_footer=False)
        # 页眉可以是表格, 页脚不会: 前后两页底部一样的表多半是空白的样表
        tables = [i for i, item in enumerate(page) if isinstance(item, Table)]
        below = range(max([-1, *header, *tables]) + 1, len(page))
        footer = self.read_margin(page, reversed(below), numbers, is_footer=True)[::-1]

        body = [i for i in range(len(page)) if i not in header and i not in footer]
        if not body:  # 整页都和前后页一样, 比如每页一张扫描图, 那就是正文
            body = [i for i in header + footer if i not in numbers and not is_artifact(page[i])]
        header, footer = ([i for i in part if i not in numbers and i not in body] for part in (header, footer))
        self.headers |= {(page[i].text, round(page[i].middle)) for i in header if page[i].text != IMAGE}
        return self.unwritten(page[i] for i in header), [page[i] for i in body], self.unwritten(page[i] for i in footer)

    def read_margin(self, page: list[Item], order: Iterable[int], numbers: set[int], is_footer: bool) -> list[int]:
        """从纸边数起哪些行是页眉页脚, 页码只会有一个, 图不挡着后面的"""

        found: list[int] = []
        for i in order:
            is_number = i in numbers and numbers.isdisjoint(found)
            if is_number or self.is_margin(page[i], is_footer):
                found.append(i)
            elif page[i].text != IMAGE:
                break
        return found

    def is_margin(self, line: Item, is_footer: bool) -> bool:
        # 只有页脚会夹着光是一个数的页码, 每页开头的“附件1”“附件2”也会跟着页数增加
        if is_artifact(line) or is_footer and mask(line.text) in self.numbered:
            return True
        if self.is_tagged:
            return False
        # 换了一节, 左右的边距不同了, 页眉的高低和写的还是一样
        if not is_footer and (line.text, round(line.middle)) in self.headers:
            return True
        return any(wording(other) == wording(line) for other in self.nearby(line))

    def is_proven(self, line: Item) -> bool:
        """光是一个数的, 要前后页同样高的地方也是, 或者正好是第几页"""

        if not PLAIN.fullmatch(line.text) or is_artifact(line) or line.text.strip(" .·•|") == str(line.page):
            return True
        return any(is_page_number(other.text) for other in self.level(line))

    def level(self, line: Item) -> list[Item]:
        """前后各两页同样高的, 单双页的页眉页脚可以不同"""

        pages = self.pages[max(line.page - 3, 0) : line.page - 1] + self.pages[line.page : line.page + 2]
        return [other for page in pages for other in page if abs(line.middle - other.middle) < SAME]

    def nearby(self, line: Item) -> list[Item]:
        """前后页同一个地方的"""

        return [other for other in self.level(line) if abs(line.left - other.left) < SAME]

    def unwritten(self, lines: Iterable[Item]) -> list[Item]:
        """去掉页码和前面写过的"""

        fresh = []
        for line in lines:
            text, content = wording(line)
            if mask(text) in self.numbered:
                text = without_number(text, self.numbered[mask(text)])
            if (text, content) not in self.written:
                self.written.add((text, content))
                fresh.append(replace(line, text=text) if isinstance(line, Line) else line)
        return fresh


def is_artifact(item: Item) -> bool:
    return all(line.style.artifact for line in lines_in([item]))


def wording(item: Item) -> tuple[str, int]:
    """除了页码写的是什么, 是哪一张图"""

    return without_told(item.text), item.content if isinstance(item, Line) else 0
