from radiant.tables import Row

MERGES = {"clmgf": (0, "restart"), "clmrg": (0, "continue"), "clvmgf": (1, "restart"), "clvmrg": (1, "continue")}
"""格的合并: 横着还是竖着, 开头还是接着上一格"""

IDENTITY = {"ts", "tposx", "tposy", "tposnegx", "tposnegy", "trautofit"}
"""整张表才有的设置"""


class RowSettings:
    """一行的设置, 写在这一行的前面或后面, 后面几行可以沿用"""

    def __init__(self) -> None:
        self.left = 0
        self.edges: list[int] = []
        """各格的右边"""
        self.merges: list[tuple[str, str]] = []
        self.merge = ["", ""]
        """下一格的合并, 写在它的右边前面"""
        self.identity: dict[str, int] = {}

    def read(self, name: str, number: int) -> None:
        """一个控制字"""

        if name in MERGES:
            direction, merge = MERGES[name]
            self.merge[direction] = merge
        elif name in IDENTITY:
            self.identity[name] = number
        elif name == "trleft":
            self.left = number
        elif name == "cellx":
            self.edges.append(number)
            self.merges.append((self.merge[0], self.merge[1]))
            self.merge = ["", ""]

    def row(self) -> Row:
        """到行尾时的样子"""

        return Row([self.left, *self.edges], self.merges, tuple(sorted(self.identity.items())))
