import re
from collections.abc import Iterable

type Settings = dict[str, str]
"""CSS 设置, 名字都是小写"""

NOISE = re.compile(r"/\*.*?\*/|<!--|-->|@media[^{]*\{(?:[^{}]*\{[^{}]*\})*[^{}]*\}", re.DOTALL)
"""样式表里的注释, 给老浏览器看的注释符号, 和 Word 不理会的 @media"""

RULE = re.compile(r"([^{}]+)\{([^{}]*)\}")

SETTING = re.compile(r"""([\w-]+)\s*:\s*((?:"[^"]*"|'[^']*'|[^;"'])*)""")

FONT = re.compile(r"\d\S*\s+(.+)")
"""font 一起写了大小和字体, 字体在大小后面"""

ESCAPE = re.compile(r"\\(?:([0-9a-fA-F]{1,4}) ?|(.))")
"""CSS 的转义, 写成编码或者直接写"""


class Sheet:
    """样式表。只认标签、类、编号和它们的上下级, 不管其他的选择符"""

    def __init__(self, source: str) -> None:
        self.rules: dict[str, list[tuple[list[str], Settings]]] = {}
        """选择符的最后一节 -> 前面各节和设置"""
        self.special: dict[str, Settings] = {}
        """@ 开头的, Word 用来写编号的格式和每一节的页眉页脚"""
        for selectors, body in RULE.findall(NOISE.sub("", source)):
            settings = read_settings(body)
            for selector in filter(str.strip, selectors.split(",")):
                if selector.lstrip().startswith("@"):
                    self.special.setdefault(" ".join(selector.split()), {}).update(settings)
                else:
                    *outer, last = selector.lower().split()
                    self.rules.setdefault(last, []).append((outer, settings))

    def settings(self, names: list[str], outside: Iterable[list[str]]) -> Settings:
        """一个标签从样式表得到的设置, outside 是它外面各层标签的名字"""

        found: Settings = {}
        for outer, settings in self.matching(names):
            around = iter(outside)
            if all(any(part in layer for layer in around) for part in outer):
                found |= settings
        return found

    def matching(self, names: list[str]) -> list[tuple[list[str], Settings]]:
        """说到这个标签的规则, 还没看外层对不对得上"""

        return [rule for name in names for rule in self.rules.get(name, ())]


def names(tag: str, attributes: dict[str, str]) -> list[str]:
    """选择符能用来指一个标签的名字, 越具体的越靠后。写了几个类时 Word 当成一个带空格的名字, 所以都对不上"""

    group, name = attributes.get("class", "").lower(), attributes.get("id", "").lower()
    return [tag, f".{group}", f"{tag}.{group}", f"#{name}"]


def read_settings(text: str) -> Settings:
    """一串设置。!msorm 的是修订之前的, 不算"""

    settings = {name.lower(): value.strip() for name, value in SETTING.findall(text) if "!msorm" not in value}
    if font := FONT.search(settings.get("font", "")):
        settings.setdefault("font-family", font[1])
    return settings


def plain(value: str) -> str:
    """去掉引号和转义"""

    return ESCAPE.sub(lambda escape: chr(int(escape[1], 16)) if escape[1] else escape[2], value.strip("\"'"))
