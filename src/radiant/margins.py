import re

from radiant.lines import Line

PAGE_NUMBER = re.compile(
    r"[-—–－\s]*(第\s*)?\d+(\s*页)?(\s*[,，/|]?\s*(共\s*)?\d+(\s*页)?)?[-—–－\s]*|[-—–－\s]*[ivxIVX]+[-—–－\s]*"
)
"""印在纸上的页码"""


class Margins:
    """页眉页脚: 从纸边往里数, 前后页的同一个位置也有的行"""

    def __init__(self, pages: list[list[Line]]) -> None:
        self.places = [{_place(line) for line in page} for page in pages]
        self.written: set[str] = set()

    def split(self, page: list[Line]) -> tuple[list[Line], list[Line], list[Line]]:
        """页眉、正文、页脚, 前面写过的页眉页脚不再写"""

        start, end = 0, len(page)
        while start < end and self.is_margin(page[start]):
            start += 1
        while start < end and self.is_margin(page[end - 1]):
            end -= 1
        if start == end:  # 整页都和前后页一样, 比如每页一张扫描图, 那就是正文
            return [], [line for line in page if not is_page_number(line)], []
        return self.unwritten(page[:start]), page[start:end], self.unwritten(page[end:])

    def is_margin(self, line: Line) -> bool:
        # 单双页的页眉可以不同, 所以隔一页也算
        nearby = self.places[max(line.page - 3, 0) : line.page - 1] + self.places[line.page : line.page + 2]
        return any(_place(line) in places for places in nearby) or is_page_number(line)

    def unwritten(self, lines: list[Line]) -> list[Line]:
        """去掉页码和前面写过的"""

        fresh = []
        for line in lines:
            if line.text not in self.written and not is_page_number(line):
                self.written.add(line.text)
                fresh.append(line)
        return fresh


def is_page_number(line: Line) -> bool:
    return PAGE_NUMBER.fullmatch(line.text) is not None


def _place(line: Line) -> tuple[str, int, int]:
    return line.text, round(line.left), round(line.middle)
