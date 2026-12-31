import re

VERSIONS = {"mso": 16, "vml": 1, "msequation": 12, "true": 1}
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
    r"<!(?:(?:--)?\[if\s([^\]]*)\](?:-->|>\s*(?:<!--+>)?)"  # 开头, 有的写法让浏览器也看得见里面
    r"|(?:--\s*<!)?\[endif\](?:--)?>)",
    re.IGNORECASE,
)
"""条件注释的开头和结尾"""

QUESTION = re.compile(r"[\s(]*(!?)[\s(]*(?:(gte?|lte?)\s+)?(\w+)\s*([\d.]*)")
"""一个条件: 取反, 比较, 问什么, 版本"""


def choose(source: str) -> str:
    """条件注释里成立的展开, 不成立的去掉"""

    chosen = []
    knows_shapes = "<v:" in source
    holding: list[bool] = []
    at = 0
    for mark in MARK.finditer(source):
        if all(holding):
            chosen.append(source[at : mark.start()])
        at = mark.end()
        if mark[1] is not None:
            holding.append(holds(mark[1], knows_shapes))
        elif holding:
            holding.pop()
    return "".join(chosen) + source[at:]


def holds(condition: str, knows_shapes: bool) -> bool:
    """条件成不成立"""

    return any(all(answer(one, knows_shapes) for one in both.split("&")) for both in condition.split("|"))


def answer(question: str, knows_shapes: bool) -> bool:
    """回答一个条件"""

    found = QUESTION.match(question)
    if found is None:
        return False
    negated, compare, name, version = found.groups()
    name = name.lower()
    if negated and name == "vml":  # 给不认识图形的浏览器看的图片, 文件里没有图形时 Word 也看
        return not knows_shapes
    ours = 1 if name.startswith("support") and name not in UNSUPPORTED else VERSIONS.get(name)
    return (ours is not None and COMPARE[(compare or "").lower()](ours, float(version or 0))) != bool(negated)
