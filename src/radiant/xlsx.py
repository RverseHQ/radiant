from collections import defaultdict
from collections.abc import Iterator
from functools import cache
from xml.etree.ElementTree import Element

from radiant.book import Book, plain, rich
from radiant.drawings import Area, read_drawings
from radiant.markdown import BR, IMAGE, MARKUP, NOTE, inline, write_table
from radiant.package import Package

type Place = tuple[int, int]
"""第几行第几列, 都从 1 数"""


def read(package: Package) -> str:
    """把 xlsx 读成 Markdown, 内容和人在 Excel 里看到的一致"""

    book = Book(package)
    document = []
    for entry in package.root.iter("sheet"):
        if entry.get("state", "visible") != "visible":
            continue
        document.append(f"## {inline(entry.attrib['name'])}")
        kind, path = package.linked[entry.attrib["id"]]
        if kind == "worksheet":
            document += Sheet(book, path).read()
        else:  # 单独占一张表的图表
            document.append(IMAGE.translate(MARKUP))
    return "\n\n".join(document) + "\n"


class Sheet:
    """一张工作表"""

    def __init__(self, book: Book, path: str) -> None:
        self.book = book
        self.root = book.package.parse(path)
        self.linked = book.package.links(path).values()
        self.merges = [_area(merge.attrib["ref"]) for merge in self.root.iter("mergeCell")]
        self.hidden_rows: set[int] = set()
        self.hidden_columns: set[int] = set()
        for column in self.root.iter("col"):
            if _is_hidden(column, "width"):
                self.hidden_columns.update(range(int(column.attrib["min"]), int(column.attrib["max"]) + 1))
        self.cells: dict[Place, str] = {}
        """每一格看到的字, 隐藏的也在"""

    def read(self) -> list[str]:
        """表格, 后面是批注和文本框"""

        self.read_cells()
        self.merge_cells()
        after = self.add_comments() + self.add_drawings()
        return self.table() + after

    def read_cells(self) -> None:
        """读有内容的格, 没写位置的就接着上一格"""

        hides_zero = any(view.get("showZeros") in ("0", "false") for view in self.root.iter("sheetView"))
        row = 0
        for line in self.root.iter("row"):
            row = int(line.get("r", row + 1))
            column = 0
            if _is_hidden(line, "ht"):
                self.hidden_rows.add(row)
            for cell in line:
                column = _place(cell.attrib["r"])[1] if "r" in cell.attrib else column + 1
                text = self.book.show(cell, hides_zero) if len(cell) else ""
                if text:
                    self.cells[row, column] = text

    def merge_cells(self) -> None:
        """合并的格只留左上角的字, 被盖住的格里可能还存着别的"""

        last_row = max((row for row, _ in self.cells), default=0)
        last_column = max((column for _, column in self.cells), default=0)
        for area in self.merges:
            top, left, bottom, right = area
            text = self.cells.get((top, left))
            for row in range(top, min(bottom, last_row) + 1):
                for column in range(left, min(right, last_column) + 1):
                    self.cells.pop((row, column), None)
            corner = self.corner(area)
            if text and corner:
                self.cells[corner] = text

    def add_comments(self) -> list[str]:
        """批注在格里只有标记, 内容另写一行"""

        comments = {}
        for comment in self.linked_items("comments", "comment"):
            comments[_place(comment.attrib["ref"])] = "".join(rich(text) for text in comment.findall("text"))

        threads = defaultdict(list)
        for comment in self.linked_items("threadedComment", "threadedComment"):
            author = self.book.people.get(comment.get("personId"), "")
            threads[_place(comment.attrib["ref"])].append(f"{author}：{plain(comment.findtext('text', ''))}")
        comments |= {place: BR.join(lines) for place, lines in threads.items()}  # 上面读到的是给旧版 Excel 看的说明

        lines = []
        for place, text in sorted(comments.items()):
            shown = self.shown_place(place)
            if shown:
                self.book.comments += 1
                label = f"批注{self.book.comments}"
                self.append(shown, f"{NOTE}{label}]")
                lines.append(f"[^{label}]: {inline(text)}")
        return lines

    def add_drawings(self) -> list[str]:
        """图片写在它左上角那一格, 文本框里的字不是哪一格的, 另写一行"""

        lines = []
        for root in self.linked_parts("drawing"):
            for area, content in read_drawings(root):
                corner = self.corner(area)
                shown = self.shown_place(corner) if corner else None
                if shown and content == IMAGE:
                    self.append(shown, IMAGE)
                elif shown:
                    lines.append(f"文本框 {_letters(shown[1])}{shown[0]}：{inline(content)}")
        return lines

    def table(self) -> list[str]:
        """只写有内容的行列, 第一列是行号, 表头是列字母"""

        rows: defaultdict[int, dict[int, str]] = defaultdict(dict)
        for (row, column), text in sorted(self.cells.items()):
            shown = "" if row in self.hidden_rows or column in self.hidden_columns else inline(text)
            if shown:
                rows[row][column] = shown
        if not rows:
            return []

        columns = sorted({column for cells in rows.values() for column in cells})
        header = ["行", *map(_letters, columns)]
        return [write_table([header, *([str(row), *(cells.get(c, "") for c in columns)] for row, cells in rows.items())])]

    def corner(self, area: Area) -> Place | None:
        """一片格子看得见的左上角, 全隐藏了就没有"""

        top, left, bottom, right = area
        row = next((row for row in range(top, bottom + 1) if row not in self.hidden_rows), None)
        column = next((column for column in range(left, right + 1) if column not in self.hidden_columns), None)
        return None if row is None or column is None else (row, column)

    def shown_place(self, place: Place) -> Place | None:
        """这个位置的东西写在哪一格, 合并的格算左上角, 隐藏的没有"""

        row, column = place
        for top, left, bottom, right in self.merges:
            if top <= row <= bottom and left <= column <= right:
                return self.corner((top, left, bottom, right))
        return self.corner((row, column, row, column))

    def append(self, place: Place, text: str) -> None:
        """接在一格的字后面"""

        self.cells[place] = self.cells.get(place, "") + text

    def linked_parts(self, kind: str) -> Iterator[Element]:
        """这张表引用的某一种部件"""

        return (self.book.package.parse(path) for linked_kind, path in self.linked if linked_kind == kind)

    def linked_items(self, kind: str, tag: str) -> Iterator[Element]:
        """这张表引用的某一种部件里的每个元素"""

        return (element for part in self.linked_parts(kind) for element in part.iter(tag))


def _is_hidden(line: Element, size: str) -> bool:
    """行或列是不是隐藏的, 高度或宽度是 0 也看不见"""

    return line.get("hidden") in ("1", "true") or float(line.get(size, 1)) == 0


def _area(reference: str) -> Area:
    """A1:C3 这样的范围"""

    first, _, last = reference.partition(":")
    return *_place(first), *_place(last or first)


@cache
def _place(reference: str) -> Place:
    """C37 是第 37 行第 3 列"""

    letters = reference.rstrip("0123456789")
    column = 0
    for letter in letters:
        column = column * 26 + ord(letter) - 64
    return int(reference[len(letters) :]), column


def _letters(column: int) -> str:
    """第几列的列字母"""

    letters = ""
    while column:
        column, rest = divmod(column - 1, 26)
        letters = chr(65 + rest) + letters
    return letters
