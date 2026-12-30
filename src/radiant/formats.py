import re
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Context, Decimal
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
    30: "m/d/yy",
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

SYSTEM = {"[$-F800]": 31, "[$-x-sysdate]": 31, "[$-F400]": 21, "[$-x-systime]": 21}
"""跟着系统设置走的长日期和时间, 用中文 Windows 默认的样子"""

TOKEN = re.compile(
    r"""
      "(?P<quoted>[^"]*)" | [\\!](?P<escaped>.) | (?P<space>_.) | (?P<fill>\*.)
    | (?P<chinese>\[\$-(?:804|zh-CN)[^\]]*\]) | \[\$(?P<currency>[^\]-]*)[^\]]*\]
    | \[(?P<condition>[<>=]+-?\d+\.?\d*)\] | \[(?P<elapsed>h+|m+|s+)\] | (?P<setting>\[[^\]]*\])
    | (?P<value>General|G/通用格式|@) | (?P<half>AM/PM|A/P|上午/下午)
    | (?P<exponent>E[+-]0+) | (?P<date>y+|m+|d+|h+|s+|a{3,4}|e+) | (?P<split>(?<=s)\.0+)
    | (?P<digit>[0#?]) | (?P<point>\.) | (?P<comma>,) | (?P<percent>%) | (?P<slash>/)
    | (?P<end>;) | (?P<plain>.)
    """,
    re.VERBOSE | re.IGNORECASE | re.DOTALL,
)
"""格式代码里的一个记号"""

PRECISE = Context(prec=400, rounding=ROUND_HALF_UP)
"""Excel 的数最大到 10 的 308 次方, 默认精度装不下"""

LAST_DAY = 2958465
"""9999 年 12 月 31 日, Excel 的最后一天"""

LITERAL = ("space", "quoted", "escaped", "currency", "plain")
"""原样写出来的记号"""

type Section = list[tuple[str, str]]
"""格式代码的一段, 每个记号是种类和内容"""

WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
"""英文星期"""

MONTHS = [
    "January",
    "February",
    "March",
    "April",
    "May",
    "June",
    "July",
    "August",
    "September",
    "October",
    "November",
    "December",
]
"""英文月份"""


def show_number(stored: str, code: str, first_day: int = 0) -> str:
    """存着的数按格式写成看到的样子, 认不出的格式按常规写

    first_day 是文件里的第 0 天在 1900 年日历上是第几天
    """

    number = Decimal(f"{float(stored):.15g}")  # Excel 只认 15 位有效数字
    section, number = _choose(_sections(code), number)
    kinds = {kind for kind, _ in section}
    if kinds & {"date", "elapsed"}:
        days = number + first_day
        return _date(section, days) if 0 <= days <= LAST_DAY else _general(number)  # 超出的 Excel 只画一排 #
    if {"digit", "slash"} <= kinds:  # 分数
        return _general(number)
    if "digit" in kinds:
        return _digits(section, number)
    return _fill(section, _general(number))


def show_text(text: str, code: str) -> str:
    """文字也可以有格式, 比如前后加字, 或者整个不显示"""

    sections = _sections(code)
    return _fill(sections[-1], text) if len(sections) > 3 or ("value", "@") in sections[-1] else text


@cache
def _sections(code: str) -> list[Section]:
    """格式代码按分号分成几段"""

    code = next((BUILTIN[number] for mark, number in SYSTEM.items() if mark in code), code)
    sections: list[Section] = [[]]
    for match in TOKEN.finditer(code):
        kind = match.lastgroup or ""
        text = match[kind]
        if kind == "end":
            sections.append([])
        elif kind in LITERAL:
            sections[-1].append(("literal", " " if kind == "space" else text))
        elif kind == "date":
            sections[-1].append((kind, text.lower()))
        elif kind not in ("fill", "setting"):
            sections[-1].append((kind, text))
    return sections


def _choose(sections: list[Section], number: Decimal) -> tuple[Section, Decimal]:
    """这个数用哪一段。按正负分段时, 负数那段自己写负号"""

    if any(kind == "condition" for section in sections for kind, _ in section):
        for section in sections:
            if all(_holds(text, number) for kind, text in section if kind == "condition"):
                return section, number
        return [("value", "")], number

    if number < 0 and len(sections) > 1:
        return sections[1], -number
    if number == 0 and len(sections) > 2:
        return sections[2], number
    return sections[0], number


def _holds(condition: str, number: Decimal) -> bool:
    """像 >=10000 这样的条件成不成立"""

    sign = condition.rstrip("-.0123456789")
    limit = Decimal(condition.removeprefix(sign))
    return ("<" in sign and number < limit) or (">" in sign and number > limit) or ("=" in sign and number == limit)


def _fill(section: Section, shown: str) -> str:
    """只有一处填内容的格式, 也可能一处都没有"""

    return "".join(shown if kind == "value" else text for kind, text in section if kind in ("value", "literal"))


def _general(number: Decimal) -> str:
    """常规格式, 最多写 11 个字符, 写不下用科学计数"""

    size = abs(number)
    shown = _round(number, max(10 - len(str(int(size))), 0))
    if size >= 10**11 or (size < Decimal("0.0001") and shown != number):
        mantissa, exponent = f"{_round(number, 5 - number.adjusted()):E}".split("E")
        return f"{Decimal(mantissa).normalize():f}E{int(exponent):+03d}"
    return f"{shown:f}".rstrip("0").rstrip(".") if shown % 1 else f"{shown:.0f}"


def _round(number: Decimal, places: int) -> Decimal:
    """四舍五入到几位小数, 负的是往整数部分去"""

    return number.quantize(Decimal(1).scaleb(-places), context=PRECISE)


def _digits(section: Section, number: Decimal) -> str:
    """把数填进 0 和 #, 夹在中间的字原样留下"""

    kinds = [kind for kind, _ in section]
    point = kinds.index("point") if "point" in kinds else len(kinds)
    places = kinds[point:].count("digit")
    last = max(i for i, kind in enumerate(kinds) if kind == "digit")
    number = number.scaleb(2 * kinds.count("percent") - 3 * kinds[last:].count("comma"))  # 末尾一个逗号缩小一千倍

    if "exponent" in kinds:
        step = kinds[:point].count("digit") or 1  # 整数写几位, 指数就几个一跳
        rounded = _round(number, places + step - 1 - number.adjusted())
        power = rounded.adjusted() // step * step if number else 0
        number = number.scaleb(-power)
        section = [(kind, f"E{power:+0{len(text) - 1}d}" if kind == "exponent" else text) for kind, text in section]

    number = _round(number, places)
    whole, _, decimals = f"{number.copy_abs():f}".partition(".")
    shown = _whole(section[:point], whole.lstrip("0"), grouped="comma" in kinds[: min(point, last)])
    if point < len(kinds):
        shown += "." + _decimals(section[point:], decimals)
    return "-" + shown if number < 0 else shown


def _whole(section: Section, digits: str, grouped: bool) -> str:
    """整数从右往左填, 最左边一位收下剩下的全部"""

    shown, written = "", 0
    slots = sum(kind == "digit" for kind, _ in section)
    for kind, text in reversed(section):
        if kind != "digit":
            shown = (text if kind in ("literal", "percent", "exponent") else "") + shown
            continue
        slots -= 1
        for _ in range(1 if slots else max(len(digits), 1)):
            digit = digits[-1:] or ("0" if text == "0" else "")
            comma = "," if grouped and digit and written and written % 3 == 0 else ""
            shown = digit + comma + shown
            digits, written = digits[:-1], written + 1
    return shown


def _decimals(section: Section, digits: str) -> str:
    """小数从左往右填, # 不写末尾的 0"""

    shown = ""
    for kind, text in section:
        if kind == "digit":
            shown += digits[0] if text == "0" or digits.strip("0") else ""
            digits = digits[1:]
        elif kind in ("literal", "percent", "exponent"):
            shown += text
    return shown


def _date(section: Section, number: Decimal) -> str:
    """日期和时间, 整数部分是天数, 小数部分是一天里的时间"""

    places = max((len(text) - 1 for kind, text in section if kind == "split"), default=0)
    seconds = _round(number * 86400, places)
    days, clock = divmod(seconds, 86400)
    year, month, day, weekday = _calendar(int(days))
    hour, minute, second = int(clock // 3600), int(clock // 60 % 60), int(clock % 60)
    clock_hour = (hour % 12 or 12) if any(kind == "half" for kind, _ in section) else hour
    elapsed = {"h": seconds // 3600, "m": seconds // 60, "s": seconds // 1}
    chinese = any(kind == "chinese" for kind, _ in section)
    chinese_weekday = "一二三四五六日"[weekday]
    values = {
        "y": f"{year % 100:02d}",
        "yy": f"{year % 100:02d}",
        "m": str(month),
        "mm": f"{month:02d}",
        "mmm": f"{month}月" if chinese else MONTHS[month - 1][:3],
        "mmmm": f"{month}月" if chinese else MONTHS[month - 1],
        "mmmmm": MONTHS[month - 1][0],
        "d": str(day),
        "dd": f"{day:02d}",
        "ddd": "周" + chinese_weekday if chinese else WEEKDAYS[weekday][:3],
        "dddd": "星期" + chinese_weekday if chinese else WEEKDAYS[weekday],
        "aaa": "周" + chinese_weekday if chinese else chinese_weekday,
        "aaaa": "星期" + chinese_weekday,
        "h": str(clock_hour),
        "hh": f"{clock_hour:02d}",
        "s": str(second),
        "ss": f"{second:02d}",
    }

    shown = ""
    for i, (kind, text) in enumerate(section):
        match kind:
            case "date" if text in ("m", "mm") and _is_minute(section, i):
                shown += f"{minute:0{len(text)}d}"
            case "date":
                shown += values.get(text, str(year))
            case "elapsed":
                shown += f"{int(elapsed[text[0].lower()]):0{len(text)}d}"
            case "split":
                shown += f"{clock % 1:.{places}f}"[1:]
            case "half":
                shown += text.split("/")[hour >= 12]
            case "chinese" | "condition" | "value":
                pass
            case _:
                shown += text
    return shown


def _is_minute(section: Section, index: int) -> bool:
    """m 紧跟着小时或者后面是秒, 就是分钟, 不然是月"""

    units = [text[0].lower() if kind in ("date", "elapsed") else "" for kind, text in section]
    before = "".join(units[:index])
    after = "".join(units[index + 1 :])
    return before.endswith("h") or after.startswith("s")


def _calendar(days: int) -> tuple[int, int, int, int]:
    """第几天是哪年哪月哪日星期几。Excel 当 1900 年有 2 月 29 日, 第 0 天写成 1 月 0 日"""

    if days in (0, 60):
        return (1900, 1, 0, 5) if days == 0 else (1900, 2, 29, 2)

    day = date(1899, 12, 30) + timedelta(days + (days < 60))
    return day.year, day.month, day.day, (days - 2) % 7
