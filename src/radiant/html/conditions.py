import re

VERSIONS = {"mso": 16, "vml": 1, "msequation": 12}
"""Word 认得的几样东西, 和它报的版本。以 support 开头的它也都支持"""

UNSUPPORTED = {"supportlists", "supportmisalignedrows"}
"""除了这两样"""

COMPARE = {
    "": lambda ours, asked: asked in (0, ours),
    "gte": lambda ours, asked: ours >= asked,
    "gt": lambda ours, asked: ours > asked,
    "lte": lambda ours, asked: ours <= asked,
    "lt": lambda ours, asked: ours < asked,
}
"""版本的比较, 没写版本就是只问有没有"""

MARK = re.compile(
    r"<!(?:(?:--)?\[if\s([^\]<>]*)\](?:-->|>\s*(?:<!--+>)?)"  # 开头, 有的写法让浏览器也看得见里面
    r"|(?:--\s*<!)?\[endif\](?:--)?>)",
    re.IGNORECASE,
)
"""条件注释的开头和结尾"""

QUESTION = re.compile(r"[\s(]*+(!?)[\s(]*(?:(gte?|lte?)\s+)?(\w+)\s*([\d.]*)")
"""一个条件: 取反, 比较, 问什么, 版本。几个连起来的只看第一个"""


def choose(source: str) -> str:
    """条件注释里成立的展开, 不成立的去掉"""

    chosen = []
    knows_shapes = "<v:" in source
    holding = [True]
    """各层条件连同外面的成不成立"""
    at = 0
    for mark in MARK.finditer(source):
        if holding[-1]:
            chosen.append(source[at : mark.start()])
        at = mark.end()
        if mark[1] is not None:
            holding.append(holding[-1] and holds(mark[1], knows_shapes))
        elif len(holding) > 1:
            holding.pop()
    return "".join(chosen) + source[at:]


def holds(condition: str, knows_shapes: bool) -> bool:
    """条件成不成立"""

    found = QUESTION.match(condition)
    if found is None:
        return False
    negated, compare, name, version = found.groups()
    name = name.lower()
    if negated and name == "vml":  # 给不认识图形的浏览器看的图片, 文件里没有图形时 Word 也看
        return not knows_shapes
    ours = 1 if name.startswith("support") and name not in UNSUPPORTED else VERSIONS.get(name)
    return (ours is not None and COMPARE[(compare or "").lower()](ours, float(version or 0))) != bool(negated)
