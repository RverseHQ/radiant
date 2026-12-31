import re

from radiant.markdown import STRIKE, STRIKE_END

RAISED, RAISED_END = "\x06", "\x07"
"""上标的占位符, 一段读完才知道它前面是不是数字"""

SUPERSCRIPTS = str.maketrans("0123456789+-−()ni", "⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻⁻⁽⁾ⁿⁱ")
"""有 Unicode 上标写法的字"""

POWER = re.compile(rf"(?<=\d)(?:[{STRIKE}{STRIKE_END}]*{RAISED}[0-9+\-−()ni]+ *{RAISED_END})+")
"""紧跟在数字后面的上标, 照样写成平常的字就成了另一个数: 10⁵ 和 105"""


def raise_up(text: str) -> str:
    """标成上标"""

    return RAISED + text + RAISED_END


def powers(text: str) -> str:
    """数字后面的上标写成 Unicode 的上标, 其他的照平常的字写, 免得搜不到"""

    if RAISED not in text:
        return text

    text = text.replace(RAISED_END + RAISED, "")
    text = POWER.sub(lambda power: power[0].translate(SUPERSCRIPTS), text)
    return text.replace(RAISED, "").replace(RAISED_END, "")
