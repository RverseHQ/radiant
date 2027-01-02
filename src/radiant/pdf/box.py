from bisect import bisect_left, bisect_right
from collections.abc import Iterable
from dataclasses import dataclass


@dataclass(slots=True, eq=False)
class Box:
    """页面上的一块, 单位是磅, 原点在左下角"""

    left: float
    bottom: float
    right: float
    top: float

    @property
    def width(self) -> float:
        return self.right - self.left

    @property
    def height(self) -> float:
        return self.top - self.bottom

    @property
    def center(self) -> float:
        """左右的正中"""

        return (self.left + self.right) / 2

    @property
    def middle(self) -> float:
        """上下的正中"""

        return (self.bottom + self.top) / 2

    def holds(self, other: Box) -> bool:
        """整个围住"""

        is_level = self.bottom <= other.bottom and other.top <= self.top
        return is_level and self.left <= other.left and other.right <= self.right

    def touches(self, other: Box) -> bool:
        """有没有叠在一起的地方"""

        is_level = self.bottom < other.top and other.bottom < self.top
        return is_level and self.left < other.right and other.left < self.right


class Pile:
    """很多东西, 从下往上排好, 问一处碰到谁时只看差不多高的"""

    def __init__(self, boxes: Iterable[Box]) -> None:
        self.boxes = sorted(boxes, key=lambda box: box.bottom)
        self.bottoms = [box.bottom for box in self.boxes]
        self.tallest = max((box.height for box in self.boxes), default=0)

    def touches(self, box: Box) -> bool:
        """有没有一样和它叠在一起"""

        level = slice(bisect_left(self.bottoms, box.bottom - self.tallest), bisect_right(self.bottoms, box.top))
        return any(map(box.touches, self.boxes[level]))


def around(points: Iterable[tuple[float, float]]) -> Box:
    """正好围住这些点"""

    xs, ys = zip(*points, strict=True)
    return Box(min(xs), min(ys), max(xs), max(ys))
