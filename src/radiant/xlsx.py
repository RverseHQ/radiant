import re
from collections import defaultdict
from collections.abc import Iterator
from functools import cache
from xml.etree.ElementTree import Element

from radiant.drawings import Area, read_drawings
from radiant.formats import BUILTIN, show_number, show_text
from radiant.markdown import BR, IMAGE, MARKUP, NOTE, inline, strike_out, write_table
from radiant.package import Package, switch, value
from radiant.symbols import symbols

ESCAPED = re.compile(r"_x([0-9A-Fa-f]{4})_")
"""XML 里写不了的字符, Excel 存成 _x000D_ 这样"""


def read(package: Package) -> str:
    """把 xlsx 读成 Markdown, 内容和人在 Excel 里看到的一致"""

    book = Book(package)
    document = []
    for entry in package.root.iter("sheet"):
        if entry.get("state", "visible") == "visible":
            document.append(f"## {inline(entry.attrib['name'])}")
            kind, path = package.linked[entry.attrib["id"]]
            document += Sheet(book, path).read() if kind == "worksheet" else [IMAGE.translate(MARKUP)]  # 单独一张的图表
    return "\n\n".join(document) + "\n"


class Book:
    """各张工作表共用的文字和样式"""

    def __init__(self, package: Package) -> None:
        self.package = package
        self.strings = package.part("sharedStrings").findall("si")
        self.days = 1462 if any(switch_on(p, "date1904") for p in package.root.iter("workbookPr")) else 0
        """有的文件从 1904 年开始数日期, 差这么多天"""
        self.people = {person.get("id"): person.get("displayName", "") for person in package.part("person")}
        self.comments = 0
        """写过几条批注"""

        styles = package.part("styles")
        codes = BUILTIN | {int(f.attrib["numFmtId"]): f.attrib["formatCode"] for f in styles.iter("numFmt")}
        fonts = styles.findall("fonts/font") or [Element("font")]
        self.styles = [
            (codes.get(int(xf.get("numFmtId", 0)), "General"), fonts[int(xf.get("fontId", 0))])
            for xf in styles.findall("cellXfs/xf")
        ] or [("General", fonts[0])]
        """每种单元格的数字格式和字体"""


class Sheet:
    """一张工作表"""

    def __init__(self, book: Book, path: str) -> None:
        self.book = book
        self.root = book.package.parse(path)
        self.links = list(book.package.links(path).values())
        self.hides_zero = any(view.get("showZeros") == "0" for view in self.root.iter("sheetView"))
        self.hidden_rows: set[int] = set()
        self.hidden_columns: set[int] = set()
        for column in self.root.iter("col"):
            if switch_on(column, "hidden"):
                self.hidden_columns.update(range(int(column.attrib["min"]), int(column.attrib["max"]) + 1))
        self.merges = [_area(merge.attrib["ref"]) for merge in self.root.iter("mergeCell")]
        self.cells: defaultdict[tuple[int, int], str] = defaultdict(str)
        """(行, 列) 到看见的字"""

    def read(self) -> list[str]:
        """表格, 后面跟着批注和文本框"""

        self.read_cells()
        self.merge_cells()
        after = self.add_comments() + self.add_drawings()
        return self.table() + after

    def read_cells(self) -> None:
        """读每一格的字, 合并的格左上角可能藏在隐藏的行里, 所以隐藏的也读"""

        row = 0
        for line in self.root.iter("row"):
            row = int(line.get("r", row + 1))
            if switch_on(line, "hidden"):
                self.hidden_rows.add(row)
            column = 0
            for cell in line:
                column = _position(cell.attrib["r"])[1] if "r" in cell.attrib else column + 1
                if len(cell):
                    text = self.cell(cell)
                    if text:
                        self.cells[row, column] = text

    def cell(self, cell: Element) -> str:
        """一格里看到的字"""

        code, font = self.book.styles[int(cell.get("s", 0))]
        stored = cell.findtext("v") or ""
        kind = cell.get("t", "n")
        if kind == "s":
            return show_text(_rich(self.book.strings[int(stored)], font), code) if stored else ""
        if kind == "inlineStr":
            return show_text("".join(_rich(item, font) for item in cell.findall("is")), code)
        if stored.startswith("=DISPIMG(") or (kind == "e" and cell.get("vm")):
            return IMAGE  # 放在格子里的图片, 前一种是 WPS 的写法

        if kind == "n":
            if not stored:  # 没存结果的公式, 写公式本身
                formula = cell.findtext("f")
                return f"={formula}" if formula else ""
            if self.hides_zero and float(stored) == 0:
                return ""
            text = show_number(stored, code) if not self.book.days else show_number(str(float(stored) + self.book.days), code)
        elif kind == "b":
            text = "TRUE" if stored == "1" else "FALSE"
        else:
            text = show_text(_plain(stored), code) if kind == "str" else stored
        return _styled(text, font, font)

    def corner(self, area: Area) -> tuple[int, int] | None:
        """一片范围里看得见的左上角, 全隐藏了就没有"""

        top, left, bottom, right = area
        row = next((row for row in range(top, bottom + 1) if row not in self.hidden_rows), None)
        column = next((column for column in range(left, right + 1) if column not in self.hidden_columns), None)
        return None if row is None or column is None else (row, column)

    def place(self, row: int, column: int) -> tuple[int, int] | None:
        """这个位置的东西写在哪一格, 合并的格都算左上角"""

        for area in self.merges:
            if area[0] <= row <= area[2] and area[1] <= column <= area[3]:
                return self.corner(area)
        return self.corner((row, column, row, column))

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
        """批注在格里留个标记, 内容另写一行"""

        comments = {}
        for root in self.parts("comments"):
            for comment in root.iter("comment"):
                comments[_position(comment.attrib["ref"])] = "".join(_rich(text, None) for text in comment.findall("text"))
        threads = defaultdict(list)
        for root in self.parts("threadedComment"):
            for comment in root.iter("threadedComment"):
                author = self.book.people.get(comment.get("personId"), "")
                threads[_position(comment.attrib["ref"])].append(f"{author}：{_plain(comment.findtext('text', ''))}")
        comments |= {position: BR.join(lines) for position, lines in threads.items()}  # 旧式批注里存的是给旧版看的说明

        lines = []
        for position, text in sorted(comments.items()):
            place = self.place(*position)
            if place:
                self.book.comments += 1
                self.cells[place] += f"{NOTE}批注{self.book.comments}]"
                lines.append(f"[^批注{self.book.comments}]: {inline(text)}")
        return lines

    def add_drawings(self) -> list[str]:
        """图片写在左上角那一格, 文本框里的字不属于哪一格, 另写一行"""

        lines = []
        for root in self.parts("drawing"):
            for area, content in read_drawings(root):
                corner = self.corner(area)
                place = self.place(*corner) if corner else None
                if place and content == IMAGE:
                    self.cells[place] += IMAGE
                elif place:
                    lines.append(f"文本框 {_letters(place[1])}{place[0]}：{inline(content)}")
        return lines

    def parts(self, kind: str) -> Iterator[Element]:
        """这张表引用的某一种部件"""

        return (self.book.package.parse(path) for linked, path in self.links if linked == kind)

    def table(self) -> list[str]:
        """只写有内容的行列, 第一列是行号, 表头是列字母"""

        rows: defaultdict[int, dict[int, str]] = defaultdict(dict)
        for (row, column), text in sorted(self.cells.items()):
            if row not in self.hidden_rows and column not in self.hidden_columns:
                shown = inline(text)
                if shown:
                    rows[row][column] = shown
        if not rows:
            return []

        columns = sorted({column for row in rows.values() for column in row})
        lines = [["行", *map(_letters, columns)]]
        lines += [[str(number), *(row.get(column, "") for column in columns)] for number, row in rows.items()]
        return [write_table(lines)]


def switch_on(element: Element, name: str) -> bool:
    """属性写的开关, 不写就是关"""

    return element.get(name) in ("1", "true")


def _area(reference: str) -> Area:
    """A1:C3 这样的范围"""

    first, _, last = reference.partition(":")
    return *_position(first), *_position(last or first)


@cache
def _position(reference: str) -> tuple[int, int]:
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


def _plain(text: str) -> str:
    """存着的文字还原成原来的字"""

    if "_x" in text:
        text = ESCAPED.sub(lambda match: chr(int(match[1], 16)), text)
    return text.replace("\r", "").replace("\n", BR)


def _rich(item: Element, font: Element | None) -> str:
    """一段文字, 里面每一截可以有自己的字体, 没写就用格的字体"""

    text = ""
    for part in item:
        if part.tag == "t":
            text += _styled(_plain(part.text or ""), font, font)
        elif part.tag == "r":
            own = part.find("rPr")
            text += _styled(_plain(part.findtext("t", "")), font if own is None else own, font)
    return text


def _styled(text: str, font: Element | None, default: Element | None) -> str:
    """按字体换符号、标删除线"""

    if font is None or not text:
        return text
    text = symbols(value(font, "rFont") or value(font, "name") or "", text)
    return strike_out(text) if switch(font, "strike") else text
