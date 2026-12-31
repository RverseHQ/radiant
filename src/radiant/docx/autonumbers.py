import re
from xml.etree.ElementTree import Element

from radiant.docx.numerals import numeral
from radiant.docx.styles import BODY, Styles

AUTONUMBER = re.compile(r"\s*AUTONUM(LGL|OUT)?\b(?:.*\\s\s*(\S))?", re.IGNORECASE)
"""三种编号域: 只写这一级, 写出每一级, 每级一种样子. 后面可以另设各级之间的分隔"""

OUTLINE = (
    ("upperRoman", "{}."),
    ("upperLetter", "{}."),
    ("decimal", "{}."),
    ("lowerLetter", "{})"),
    ("decimal", "({})"),
    ("lowerLetter", "({})"),
    ("lowerRoman", "({})"),
    ("lowerLetter", "({})"),
    ("lowerRoman", "({})"),
    ("decimal", "{}."),
)
"""第三种域各级的样子, 最后一个是正文的"""


class AutoNumbers:
    """老式的自动编号, 每段放一个域, 文件里不存结果. 标题按级别数, 正文在每个标题下从头数"""

    def __init__(self, styles: Styles) -> None:
        self.styles = styles
        self.headings: list[int] = []
        """各级标题数到几"""
        self.body = 0
        """最近的标题下的正文数到几"""

    def start(self, paragraph: Element, style: str | None) -> None:
        """开始读一段, 一段里放几个域也只数一次"""

        self.paragraph, self.style = paragraph, style
        self.is_counted = False

    def number(self, kind: str | None, separator: str | None) -> str:
        """现在这一段的编号"""

        level = self.styles.level(self.paragraph, self.style)
        if not self.is_counted:
            self.count(level)
            self.is_counted = True

        counts = [*self.headings, self.body] if level == BODY else self.headings
        match (kind or "").upper():
            case "LGL":
                return (separator or ".").join(map(str, counts))
            case "OUT":
                format, shape = OUTLINE[level]
                return shape.format(numeral(counts[-1], format))
        return str(counts[-1])

    def count(self, level: int) -> None:
        """数下一个, 跳过的级别是 0"""

        if level == BODY:
            self.body += 1
            return

        self.headings = [*self.headings, *[0] * BODY][: level + 1]
        self.headings[level] += 1
        self.body = 0
