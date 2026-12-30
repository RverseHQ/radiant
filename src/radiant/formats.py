import re
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from functools import cache

ACCOUNTING = '_ {0}* #,##0{1}_ ;_ {0}* -#,##0{1}_ ;_ {0}* "-"{2}_ ;_ @_ '
"""会计格式, 各处填货币符号、小数和占位"""

BUILTIN = {
    0: "General",
    1: "0",
    2: "0.00",
    3: "#,##0",
    4: "#,##0.00",
    5: "¥#,##0;¥-#,##0",
    6: "¥#,##0;¥-#,##0",
    7: "¥#,##0.00;¥-#,##0.00",
    8: "¥#,##0.00;¥-#,##0.00",
    9: "0%",
    10: "0.00%",
    11: "0.00E+00",
    14: "yyyy/m/d",
    15: "d-mmm-yy",
    16: "d-mmm",
    17: "mmm-yy",
    18: "h:mm AM/PM",
    19: "h:mm:ss AM/PM",
    20: "h:mm",
    21: "h:mm:ss",
    22: "yyyy/m/d h:mm",
    27: "yyyy年m月",
    28: "m月d日",
    29: "m月d日",
    30: "m-d-yy",
    31: "yyyy年m月d日",
    32: "h时mm分",
    33: "h时mm分ss秒",
    34: "上午/下午h时mm分",
    35: "上午/下午h时mm分ss秒",
    36: "yyyy年m月",
    37: "#,##0;-#,##0",
    38: "#,##0;-#,##0",
    39: "#,##0.00;-#,##0.00",
    40: "#,##0.00;-#,##0.00",
    41: ACCOUNTING.format("", "", ""),
    42: ACCOUNTING.format("¥", "", ""),
    43: ACCOUNTING.format("", ".00", "??"),
    44: ACCOUNTING.format("¥", ".00", "??"),
    45: "mm:ss",
    46: "[h]:mm:ss",
    47: "mm:ss.0",
    48: "##0.0E+0",
    49: "@",
    50: "yyyy年m月",
    51: "m月d日",
    52: "yyyy年m月",
    53: "m月d日",
    54: "m月d日",
    55: "上午/下午h时mm分",
    56: "上午/下午h时mm分ss秒",
    57: "yyyy年m月",
    58: "m月d日",
}
"""文件里只写编号的格式, 中文 Excel 里的样子"""

TOKEN = re.compile(
    r"""
      "(?P<quoted>[^"]*)" | [\\!](?P<escaped>.) | _(?P<space>.) | (?P<fill>\*.)
    | (?P<system>\[\$-F[48]00\]) | \[\$(?P<currency>[^\]-]*)[^\]]*\]
    | \[(?P<condition>[<>=]+-?[\d.]+)\] | \[(?P<elapsed>h+|m+|s+)\] | (?P<setting>\[[^\]]*\])
    | (?P<general>General|G/通用格式) | (?P<half>AM/PM|A/P|上午/下午)
    | (?P<exponent>E[+-]0+) | (?P<date>y+|m+|d+|h+|s+|a{3,4}|e+) | (?P<split>(?<=s)\.0+)
    | (?P<digit>[0#?]) | (?P<point>\.) | (?P<comma>,) | (?P<percent>%) | (?P<slash>/)
    | (?P<text>@) | (?P<end>;) | (?P<plain>.)
    """,
    re.VERBOSE | re.IGNORECASE | re.DOTALL,
)
"""格式代码里的一个记号"""

type Token = tuple[str, str]
"""种类和内容"""

WEEKDAYS = "一二三四五六日"
"""星期, 从周一开始"""

MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
"""英文月份"""


def show_number(stored: str, code: str) -> str:
    """存着的数按格式写成看到的样子, 认不出的格式按常规写"""

    number = Decimal(f"{float(stored):.15g}")  # Excel 只认 15 位有效数字
    section, number = _choose(_sections(code), number)
    kinds = {kind for kind, _ in section}
    if kinds & {"date", "elapsed", "system"}:
        return _date(section, number)
    if "digit" in kinds and "slash" not in kinds:
        return _number(section, number)
    if kinds & {"general", "text", "digit"}:
        shown = _general(number)
        return (
            "".join(shown if kind in ("general", "text") else text for kind, text in section) if "digit" not in kinds else shown
        )
    return _literals(section)


def show_text(text: str, code: str) -> str:
    """文字也可以有格式, 比如前后加字, 或者整个不显示"""

    sections = _sections(code)
    if len(sections) < 4 and ("text", "@") not in sections[-1]:
        return text
    return "".join(text if kind == "text" else literal for kind, literal in sections[-1])


@cache
def _sections(code: str) -> list[list[Token]]:
    """格式代码按分号分开, 每段是一串记号, 只留下看得见的内容"""

    sections: list[list[Token]] = [[]]
    for match in TOKEN.finditer(code):
        kind = match.lastgroup or ""
        text = match[kind]
        match kind:
            case "end":
                sections.append([])
            case "space":
                sections[-1].append(("literal", " "))
            case "quoted" | "escaped" | "currency" | "plain":
                sections[-1].append(("literal", text))
            case "fill" | "setting":
                pass
            case _:
                sections[-1].append((kind, text))
    return sections


def _choose(sections: list[list[Token]], number: Decimal) -> tuple[list[Token], Decimal]:
    """这个数用哪一段, 段里自己写了负号的给绝对值"""

    if any(kind == "condition" for section in sections for kind, _ in section):
        for section in sections:
            condition = next((text for kind, text in section if kind == "condition"), "")
            if not condition or _holds(condition, number):
                return [token for token in section if token[0] != "condition"], number
        return [("general", "")], number

    if number < 0 and len(sections) > 1:
        return sections[1], -number
    if number == 0 and len(sections) > 2:
        return sections[2], number
    return sections[0], number


def _holds(condition: str, number: Decimal) -> bool:
    """像 >=10000 这样的条件成不成立"""

    sign = condition.rstrip("-.0123456789")
    limit = Decimal(condition[len(sign) :])
    return {
        "<": number < limit,
        "<=": number <= limit,
        ">": number > limit,
        ">=": number >= limit,
        "=": number == limit,
        "<>": number != limit,
    }.get(sign, False)


def _literals(section: list[Token]) -> str:
    return "".join(text for kind, text in section if kind == "literal")


def _general(number: Decimal) -> str:
    """常规格式, 最多写 11 个字符, 写不下用科学计数"""

    size = abs(number)
    if size and (size >= 10**11 or size < Decimal("0.0001")):
        mantissa, exponent = f"{_round(number, 5 - number.adjusted()):.5E}".split("E")
        return f"{mantissa.rstrip('0').rstrip('.')}E{int(exponent):+03d}"

    whole = len(str(int(size)))
    shown = f"{_round(number, max(10 - whole, 0)):f}"
    return shown.rstrip("0").rstrip(".") if "." in shown else shown


def _round(number: Decimal, places: int) -> Decimal:
    """四舍五入到几位小数, 负的是往整数部分去"""

    return number.quantize(Decimal(1).scaleb(-places), ROUND_HALF_UP)


def _number(section: list[Token], number: Decimal) -> str:
    """把数字从右到左填进 0 和 #, 夹在中间的字原样留下"""

    kinds = [kind for kind, _ in section]
    last = len(kinds) - 1 - kinds[::-1].index("digit")
    point = kinds.index("point") if "point" in kinds else len(kinds)
    first = kinds.index("digit")
    grouped = "comma" in kinds[first : min(point, last)]
    number = number.scaleb(2 * kinds.count("percent") - 3 * kinds[last:].count("comma"))
    places = kinds[point:].count("digit")

    exponent = ""
    if "exponent" in kinds:
        power = number.adjusted() if number else 0
        number = _round(number.scaleb(-power), places)
        exponent = f"E{power:+03d}"
    number = _round(number, places)

    whole, _, decimals = f"{abs(number):f}".partition(".")
    whole = whole.lstrip("0")
    shown = {}
    slots = [i for i in range(min(point, len(kinds))) if kinds[i] == "digit"]
    position = 0
    for i in reversed(slots):
        digits = ""
        while position < len(whole) or not digits:
            digit = whole[-1 - position] if position < len(whole) else {"0": "0", "?": " "}.get(section[i][1], "")
            comma = "," if grouped and digit.strip() and position and position % 3 == 0 else ""
            digits = digit + comma + digits
            position += 1
            if i != slots[0]:
                break
            if position >= len(whole):
                break
        shown[i] = digits

    slots = [i for i in range(point, len(kinds)) if kinds[i] == "digit"]
    for place, i in enumerate(slots):
        rest = decimals[place:].strip("0")
        shown[i] = decimals[place] if rest or any(section[j][1] == "0" for j in slots[place:]) else ""

    for i, (kind, text) in enumerate(section):
        match kind:
            case "literal" | "percent":
                shown[i] = text
            case "point":
                shown[i] = "."
            case "exponent":
                shown[i] = exponent
    return "-" * (number < 0) + "".join(shown.get(i, "") for i in range(len(kinds)))


def _date(section: list[Token], number: Decimal) -> str:
    """日期和时间, 整数部分是天数, 小数部分是一天里的时间"""

    if ("system", "[$-F800]") in section:
        section = _sections(BUILTIN[31])[0]
    elif ("system", "[$-F400]") in section:
        section = _sections(BUILTIN[21])[0]
    if not 0 <= number < 2958466:
        return _general(number)  # Excel 只画一排 #

    places = max((len(text) - 1 for kind, text in section if kind == "split"), default=0)
    seconds = _round(number * 86400, places)
    days, clock = divmod(seconds, 86400)
    year, month, day, weekday = _calendar(int(days))
    hour, minute, second = int(clock // 3600), int(clock // 60 % 60), int(clock % 60)
    has_half = any(kind == "half" for kind, _ in section)
    units = [text[0].lower() if kind in ("date", "elapsed") else "" for kind, text in section]

    shown = ""
    for i, (kind, text) in enumerate(section):
        size = len(text)
        unit = units[i]
        if unit == "m":
            before = next((u for u in reversed(units[:i]) if u), "")
            after = next((u for u in units[i + 1 :] if u), "")
            unit = "minute" if before == "h" or after == "s" else "m"
        match kind:
            case "literal":
                shown += text
            case "slash" | "point" | "comma" | "percent" | "digit":
                shown += text
            case "split":
                shown += f"{clock % 1:.{places}f}"[1:]
            case "half":
                names = ("上午", "下午") if text == "上午/下午" else text.split("/")
                shown += names[hour >= 12]
            case "elapsed":
                total = seconds // {"h": 3600, "m": 60, "s": 1}[text[0].lower()]
                shown += f"{int(total):0{size}d}"
            case "date":
                match unit:
                    case "y" | "e":
                        shown += f"{year % 100:02d}" if unit == "y" and size <= 2 else str(year)
                    case "m":
                        shown += f"{month:0{size}d}" if size <= 2 else MONTHS[month - 1]
                    case "d":
                        shown += f"{day:0{size}d}" if size <= 2 else "周" + WEEKDAYS[weekday]
                    case "a":
                        shown += ("星期" if size == 4 else "周") + WEEKDAYS[weekday]
                    case "h":
                        shown += f"{(hour % 12 or 12) if has_half else hour:0{size}d}"
                    case "minute":
                        shown += f"{minute:0{size}d}"
                    case "s":
                        shown += f"{second:0{size}d}"
    return shown


def _calendar(days: int) -> tuple[int, int, int, int]:
    """第几天是哪年哪月哪日星期几。Excel 当 1900 年有 2 月 29 日, 第 0 天写成 1 月 0 日"""

    if days in (0, 60):
        return (1900, 1, 0, 5) if days == 0 else (1900, 2, 29, 2)

    day = date(1899, 12, 30) + timedelta(days + (days < 60))
    return day.year, day.month, day.day, (days - 2) % 7
