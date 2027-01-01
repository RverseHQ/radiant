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
