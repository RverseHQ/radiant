import re
from collections.abc import Callable
from xml.etree.ElementTree import Element

FORMULAS = {
    "f": "{num}/{den}",
    "sSup": "{e}^{sup}",
    "sSub": "{e}_{sub}",
    "sSubSup": "{e}_{sub}^{sup}",
    "sPre": "_{sub}^{sup}{e}",
    "limLow": "{e}_{lim}",
    "limUpp": "{e}^{lim}",
    "func": "{fName} {e}",
}
"""公式结构的线性写法"""

STRUCTURES = {*FORMULAS, "rad", "nary", "d", "m", "eqArr", "acc", "bar"}
"""写成一行时需要补符号的公式结构"""


def formula(el: Element, read: Callable[[Element], str]) -> str:
    """把立体的公式写成一行, 比如 (a+b)/c"""

    def arg(name: str) -> str:
        part = el.find(name)
        text = "" if part is None else read(part)
        return text if name in ("e", "fName") or re.fullmatch(r"\w?|[\d.]+", text) else f"({text})"

    def char(name: str, default: str) -> str:
        found = el.find(f"{el.tag}Pr/{name}")
        return default if found is None else found.get("val", "")

    match el.tag:
        case "f" if char("type", "bar") == "noBar":
            return f"{arg('num')}¦{arg('den')}"
        case "rad":
            return f"√({arg('deg')}&{arg('e')})" if arg("deg") else f"√({arg('e')})"
        case "nary":
            limits = "".join(mark + arg(name) for mark, name in (("_", "sub"), ("^", "sup")) if arg(name))
            return f"{char('chr', '∫')}{limits} {arg('e')}"
        case "d":
            return char("begChr", "(") + char("sepChr", "|").join(map(read, el.findall("e"))) + char("endChr", ")")
        case "m":
            return "; ".join(", ".join(map(read, row.findall("e"))) for row in el.findall("mr"))
        case "eqArr":
            return "; ".join(map(read, el.findall("e")))
        case "acc":
            return arg("e") + char("chr", "\u0302")
        case "bar":
            return arg("e") + "\u0305"
    return FORMULAS[el.tag].format_map({part.tag: arg(part.tag) for part in el})
