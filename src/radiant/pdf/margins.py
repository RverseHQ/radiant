from itertools import takewhile

from radiant.markdown import IMAGE
from radiant.pdf.lines import Line
from radiant.pdf.tables import Item


class Margins:
    """页眉页脚: 从纸边往里数, 前后页的同一个位置也有的行"""

    def __init__(self, pages: list[list[Item]]) -> None:
        self.places = [{_place(line) for line in page} for page in pages]
        self.written: set[object] = set()

    def split(self, page: list[Item]) -> tuple[list[Item], list[Item], list[Item]]:
        """页眉、正文、页脚, 前面写过的页眉页脚不再写"""

        top = self.count_margin(page)
        # 页眉可以是表格, 页脚不会: 前后两页底部一样的表多半是空白的样表
        below = takewhile(lambda item: isinstance(item, Line) or item.is_page_number, reversed(page[top:]))
        bottom = len(page) - self.count_margin(list(below))
        if top == bottom:  # 整页都和前后页一样, 比如每页一张扫描图, 那就是正文, 只有页码也照写
            return [], [line for line in page if not line.is_page_number] or page, []
        return self.unwritten(page[:top]), page[top:bottom], self.unwritten(page[bottom:])

    def count_margin(self, lines: list[Item]) -> int:
        """从纸边数起有几行页眉页脚, 页码只会有一个"""

        numbered = False
        for i, line in enumerate(lines):
            if line.is_page_number and not numbered:
                numbered = True
            elif not self.is_repeated(line):
                return i
        return len(lines)

    def is_repeated(self, line: Item) -> bool:
        # 单双页的页眉可以不同, 所以隔一页也算
        nearby = self.places[max(line.page - 3, 0) : line.page - 1] + self.places[line.page : line.page + 2]
        return any(_place(line) in places for places in nearby)

    def unwritten(self, lines: list[Item]) -> list[Item]:
        """去掉页码和前面写过的"""

        fresh = []
        for line in lines:
            if _content(line) not in self.written and not line.is_page_number:
                self.written.add(_content(line))
                fresh.append(line)
        return fresh


def _place(line: Item) -> tuple[str, int, int]:
    return line.text, round(line.left), round(line.middle)


def _content(line: Item) -> object:
    """写的是什么, 图片只能靠位置区分"""

    return _place(line) if line.text == IMAGE else line.text
