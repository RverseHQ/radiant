from typing import NamedTuple

from radiant.page import Box, Character


class Cell(NamedTuple):
    """表格里的一格"""

    left: int
    right: int
    bottom: int


class Grid:
    """页面上的横线和竖线, 把一行字分到各格里"""

    def __init__(self, rules: list[Box]) -> None:
        self.verticals = [rule for rule in rules if rule.height > rule.width]
        self.horizontals = [rule for rule in rules if rule.height <= rule.width]

    def split(self, row: list[Character]) -> list[tuple[Cell | None, list[Character]]]:
        """一行字按竖线分开, 不在表格里的字没有格"""

        middle = row[0].middle
        borders = sorted(rule.left for rule in self.verticals if rule.bottom < middle < rule.top)
        pieces: dict[int, list[Character]] = {}
        for character in row:
            center = (character.left + character.right) / 2
            pieces.setdefault(sum(border < center for border in borders), []).append(character)
        return [
            (self._cell(borders, i, middle), piece) for i, piece in pieces.items() if any(not c.text.isspace() for c in piece)
        ]

    def _cell(self, borders: list[float], i: int, middle: float) -> Cell | None:
        """第 i 条竖线右边的格"""

        if not 0 < i < len(borders):
            return None
        left, right = borders[i - 1], borders[i]
        below = [rule.top for rule in self.horizontals if rule.top < middle and rule.left < (left + right) / 2 < rule.right]
        return Cell(round(left), round(right), round(max(below, default=0)))
