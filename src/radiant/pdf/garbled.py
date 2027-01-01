from unicodedata import category, name

from radiant.pdf.page import UNKNOWN, Page

MIXED = 3
"""一种字体里有这么多种不常见的文字, 是读错了, 不是外文"""


def hide_garbled(page: Page) -> None:
    """字体没有说明各个字是什么, 读出来就是别的字。这种字体的字都当认不出, 占了大半的页当成一张图"""

    fonts: dict[str, list[str]] = {}
    for c in page.characters:
        if not c.text.isspace():
            fonts.setdefault(c.style.font, []).append(c.text)
    garbled = {font for font, texts in fonts.items() if _is_garbled(texts)}
    if sum(len(fonts[font]) for font in garbled) > sum(map(len, fonts.values())) / 2:
        page.characters = []
        page.has_drawings = True
        return

    for c in page.characters:
        if c.style.font in garbled:
            c.text = UNKNOWN


def _is_garbled(texts: list[str]) -> bool:
    """正常的字体偶尔有一两个字没说明, 乱码的字体里各种各样, 或者没几个认得出"""

    unknown = [t for t in texts if t == UNKNOWN]
    strange = [t for t in texts if category(t)[0] in "LM" and not t.encode("gbk", "ignore")]
    scripts = {name(t, "").partition(" ")[0] for t in strange}
    return len(unknown) + len(strange) * (len(scripts) >= MIXED) > len(texts) / 10
