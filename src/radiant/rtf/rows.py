from radiant.tables import Row

MERGES = {"clmgf": (0, "restart"), "clmrg": (0, "continue"), "clvmgf": (1, "restart"), "clvmrg": (1, "continue")}
"""格的合并: 横着还是竖着, 开头还是接着上一格"""

IDENTITY = "tph", "tpv", "tpos", "tdfrmtxt", "tabsnoovrlp", "rtlrow", "trautofit"
"""整张表才有的设置的开头: 浮动的位置, 方向, 列宽随不随内容。另外还有样式 ts"""


class RowSettings:
    """一行的设置, 写在这一行的前面或后面, 后面几行可以沿用"""

    def __init__(self) -> None:
        self.left = 0
        self.edges: list[int] = []
        """各格的右边"""
        self.merges: list[tuple[str, str]] = []
        self.merge = ["", ""]
        """下一格的合并, 写在它的右边前面"""
        self.identity: dict[str, int | None] = {}

    def read(self, name: str, number: int | None) -> None:
        """一个控制字"""

        if name in MERGES:
            direction, merge = MERGES[name]
            self.merge[direction] = merge
        elif name == "ts" or name.startswith(IDENTITY) and number != 0:
            self.identity[name] = number
        elif name == "trleft":
            self.left = number or 0
        elif name == "cellx":
            self.edges.append(number or 0)
            self.merges.append((self.merge[0], self.merge[1]))
            self.merge = ["", ""]

    def row(self) -> Row:
        """到行尾时的样子"""

        return Row([self.left, *self.edges], self.merges, (self.identity,))
