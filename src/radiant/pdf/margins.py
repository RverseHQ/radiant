import re
from collections.abc import Iterable
from dataclasses import replace

from radiant.markdown import IMAGE
from radiant.pdf.lines import Line
from radiant.pdf.tables import Item, Table

TOLD = re.compile(r"第\s*\d+\s*页([\s，,/]*共\s*\d+\s*页)?|page\W{0,3}\d+(\s*(of|/)\s*\d+)?", re.IGNORECASE)
"""写在别的字旁边, 自己说明了是页码的"""

NUMBER = re.compile(r"(?<!\d)\d{1,4}(?!\d)")
"""页码最多四位"""

RUNNING = re.compile(r"[\s\-—–·|︱/]*\0(\s*/\s*\d+)?[\s\-—–·|︱/]*")
"""每页加一的那个数, 连同两边的横线和总页数"""

PLAIN = re.compile(r"[\s.·•|]*(\d+|[ivx]+)[\s.·•|]*", re.IGNORECASE)
"""光是一个数, 没有横线也没说是第几页, 也许是正文"""

SAME = 0.5
"""页眉每页都印在同一个地方, 分毫不差"""


class Margins:
    """页眉页脚: 从纸边往里数, 前后页的同一个位置也有的行, 或者文件自己说不是正文的"""

    def __init__(self, pages: list[list[Item]], is_tagged: bool) -> None:
        self.pages = pages
        self.is_tagged = is_tagged
        """文件标明了哪些是正文, 就不用猜。样表每页底下的落款也重复, 猜会猜错"""
        self.running: dict[str, int] = {}
        """夹着页码的页脚 -> 第几个数是页码, 别的数也遮住, 因为左右页和横着的页上印的地方不同, 只能靠字来认"""
        for page in pages:
            for i, line in enumerate(page):
                if i >= len(page) - 2 or _is_artifact(line):
                    self.running |= {_mask(line.text): k for o in self.nearby(line) if (k := _running(line, o)) is not None}
        self.headers: set[tuple[str, int]] = set()
        """写过的页眉在多高的地方"""
        self.written: set[object] = set()

    def split(self, page: list[Item]) -> tuple[list[Item], list[Item], list[Item]]:
        """页眉、正文、页脚, 前面写过的页眉页脚不再写, 页码不写"""

        numbers = {i for i, line in enumerate(page) if line.is_page_number and self.is_proven(line)}
        header = self.read_margin(page, range(len(page)), numbers, is_footer=False)
        # 页眉可以是表格, 页脚不会: 前后两页底部一样的表多半是空白的样表
        tables = [i for i, item in enumerate(page) if isinstance(item, Table)]
        below = range(max([-1, *header, *tables]) + 1, len(page))
        footer = self.read_margin(page, reversed(below), numbers, is_footer=True)[::-1]

        body = [i for i in range(len(page)) if i not in header and i not in footer]
        if not body:  # 整页都和前后页一样, 比如每页一张扫描图, 那就是正文
            body = [i for i in header + footer if i not in numbers and not _is_artifact(page[i])]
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
        if _is_artifact(line) or is_footer and _mask(line.text) in self.running:
            return True
        if self.is_tagged:
            return False
        # 换了一节, 左右的边距不同了, 页眉的高低和写的还是一样
        if not is_footer and isinstance(line, Line) and (line.text, round(line.middle)) in self.headers:
            return True
        return any(_look(other) == _look(line) for other in self.nearby(line))

    def is_proven(self, line: Item) -> bool:
        """光是一个数的, 要前后页同样高的地方也是, 或者正好是第几页"""

        if not PLAIN.fullmatch(line.text) or _is_artifact(line) or line.text.strip(" .·•|") == str(line.page):
            return True
        return any(other.is_page_number for other in self.level(line))

    def level(self, line: Item) -> list[Item]:
        """前后各两页同样高的, 单双页的页眉页脚可以不同"""

        pages = self.pages[max(line.page - 3, 0) : line.page - 1] + self.pages[line.page : line.page + 2]
        return [other for page in pages for other in page if abs(line.middle - other.middle) < SAME]

    def nearby(self, line: Item) -> list[Item]:
        """前后页同一个地方的"""

        return [other for other in self.level(line) if abs(line.left - other.left) < SAME]

    def without_number(self, text: str) -> str:
        """去掉夹在中间的页码"""

        numbers = list(NUMBER.finditer(text))
        place = self.running.get(_mask(text))
        if place is None:
            return text
        return RUNNING.sub(" ", text[: numbers[place].start()] + "\0" + text[numbers[place].end() :]).strip()

    def unwritten(self, lines: Iterable[Item]) -> list[Item]:
        """去掉页码和前面写过的"""

        fresh = []
        for line in lines:
            text, content = _look(line)
            text = self.without_number(text)
            if (text, content) not in self.written:
                self.written.add((text, content))
                fresh.append(replace(line, text=text) if isinstance(line, Line) else line)
        return fresh


def _is_artifact(item: Item) -> bool:
    return all(line.style.artifact for line in (item.lines if isinstance(item, Table) else [item]))


def _look(item: Item) -> tuple[str, int]:
    """除了页码写的是什么, 是哪一张图"""

    return TOLD.sub("", item.text).strip(), item.content if isinstance(item, Line) else 0


def _mask(text: str) -> str:
    """遮住所有的数"""

    return NUMBER.sub("\0", text)


def _running(line: Item, other: Item) -> int | None:
    """两页上的同一行, 第几个数差的正好是隔的页数, 别的都相同"""

    if _mask(line.text) != _mask(other.text) or PLAIN.fullmatch(line.text):
        return None
    pairs = enumerate(zip(NUMBER.findall(line.text), NUMBER.findall(other.text), strict=True))
    changed = [(i, int(some) - int(its)) for i, (some, its) in pairs if some != its]
    return changed[0][0] if len(changed) == 1 and changed[0][1] == line.page - other.page else None
