import re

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
    """样式表。只认单独的标签、类和编号, 不管其他的选择符"""

    def __init__(self, source: str) -> None:
        self.rules: dict[str, Settings] = {}
        self.special: dict[str, Settings] = {}
        """@ 开头的, Word 用来写编号的格式和每一节的页眉页脚"""
        for selectors, body in RULE.findall(NOISE.sub("", source)):
            settings = read_settings(body)
            for selector in selectors.split(","):
                selector = " ".join(selector.split())
                rules, name = (self.special, selector) if selector.startswith("@") else (self.rules, selector.lower())
                rules.setdefault(name, {}).update(settings)

    def settings(self, tag: str, attributes: dict[str, str]) -> Settings:
        """一个标签的设置, 越具体的越优先。写了几个类时 Word 当成一个带空格的名字, 所以都对不上"""

        group, name = attributes.get("class", "").lower(), attributes.get("id", "").lower()
        found: Settings = {}
        for selector in (tag, f".{group}", f"{tag}.{group}", f"#{name}"):
            found |= self.rules.get(selector, {})
        return found | read_settings(attributes.get("style", ""))


def read_settings(text: str) -> Settings:
    """一串设置。!msorm 的是修订之前的, 不算"""

    settings = {name.lower(): value.strip() for name, value in SETTING.findall(text) if "!msorm" not in value}
    if font := FONT.search(settings.get("font", "")):
        settings.setdefault("font-family", font[1])
    return settings


def plain(value: str) -> str:
    """去掉引号和转义"""

    return ESCAPE.sub(lambda escape: chr(int(escape[1], 16)) if escape[1] else escape[2], value.strip("\"'"))
