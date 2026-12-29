from radiant.lines import Line
from radiant.markdown import IMAGE


class Margins:
    """页眉页脚: 从纸边往里数, 前后页的同一个位置也有, 或者前面当页眉页脚写过的行"""

    def __init__(self, pages: list[list[Line]]) -> None:
        self.places = [{_place(line) for line in page} for page in pages]
        self.written: set[object] = set()

    def split(self, page: list[Line]) -> tuple[list[Line], list[Line], list[Line]]:
        """页眉、正文、页脚, 前面写过的页眉页脚不再写"""

        top = self.count_margin(page)
        bottom = len(page) - self.count_margin(page[top:][::-1])
        if top == bottom:  # 整页都和前后页一样, 比如每页一张扫描图, 那就是正文
            return [], [line for line in page if not line.is_page_number], []
        return self.unwritten(page[:top]), page[top:bottom], self.unwritten(page[bottom:])

    def count_margin(self, lines: list[Line]) -> int:
        """从纸边数起有几行页眉页脚, 页码只会有一个"""

        numbered = False
        for i, line in enumerate(lines):
            if line.is_page_number and not numbered:
                numbered = True
            elif not self.is_margin(line):
                return i
        return len(lines)

    def is_margin(self, line: Line) -> bool:
        # 单双页的页眉可以不同, 所以隔一页也算
        nearby = self.places[max(line.page - 3, 0) : line.page - 1] + self.places[line.page : line.page + 2]
        return _content(line) in self.written or any(_place(line) in places for places in nearby)

    def unwritten(self, lines: list[Line]) -> list[Line]:
        """去掉页码和前面写过的"""

        fresh = []
        for line in lines:
            if _content(line) not in self.written and not line.is_page_number:
                self.written.add(_content(line))
                fresh.append(line)
        return fresh


def _place(line: Line) -> tuple[str, int, int]:
    return line.text, round(line.left), round(line.middle)


def _content(line: Line) -> object:
    """写的是什么, 图片只能靠位置区分"""

    return _place(line) if line.text == IMAGE else line.text
