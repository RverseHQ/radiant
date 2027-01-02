from collections import Counter
from unicodedata import category, name

from radiant.pdf.glyphs import UNKNOWN
from radiant.pdf.page import Page

MIXED = 3
"""一种字体里有这么多种不常见的文字, 是读错了, 不是外文"""


def hide_garbled(page: Page) -> None:
    """字体没有说明各个字是什么, 读出来就是别的字。这种字体的字都当认不出, 占了大半的页当成一张图"""

    fonts: dict[str, Counter[str]] = {}
    """每种字体的每个字出现几次"""
    for (font, text), count in Counter((c.style.font, c.text) for c in page.characters).items():
        for letter in text.strip():
            fonts.setdefault(font, Counter())[letter] += count
    garbled = {font for font, letters in fonts.items() if _is_garbled(letters)}
    if sum(fonts[font].total() for font in garbled) > sum(letters.total() for letters in fonts.values()) / 2:
        page.characters = []
        page.has_drawings = True
        return

    for c in page.characters:
        if c.style.font in garbled:
            c.text = UNKNOWN


def _is_garbled(letters: Counter[str]) -> bool:
    """正常的字体偶尔有一两个字没说明, 乱码的字体里各种各样, 或者没几个认得出"""

    strange = [t for t in letters if category(t)[0] in "LM" and not t.encode("gbk", "ignore")]
    scripts = {name(t, "").partition(" ")[0] for t in strange}
    misread = sum(letters[t] for t in strange) if len(scripts) >= MIXED else 0
    return letters[UNKNOWN] + misread > letters.total() / 10
