from unicodedata import category

from radiant.pdf.page import Box, Character, Page, Picture

ICON = 12
"""比一个字还小的图多半是装饰"""


def is_garbled(page: Page) -> bool:
    """字体没有说明各个字是什么, 就会读出别的文字的字母。正常的中文页几乎没有"""

    texts = [c.text for c in page.characters if not c.text.isspace()]
    strange = [t for t in texts if category(t)[0] in "LM" and not t.encode("gbk", "ignore") or t == "\ufffd"]
    return len(strange) > len(texts) / 10


def visible_pictures(page: Page) -> list[Picture]:
    """看得见的图, 切成几条的拼回一张, 已经读到字的扫描件不算"""

    pictures: list[Picture] = []
    for image in sorted(page.images, key=lambda image: -image.top):
        last = pictures[-1] if pictures else None
        if last and image.top > last.bottom - 1 and image.left < last.right + 1 and image.right > last.left - 1:
            last.left, last.right = min(last.left, image.left), max(last.right, image.right)
            last.bottom = min(last.bottom, image.bottom)
            last.content += image.content
        else:
            pictures.append(image)
    return [p for p in pictures if min(p.width, p.height) > ICON and not _is_scan(p, page.characters)]


def _is_scan(picture: Box, characters: list[Character]) -> bool:
    """上面盖了看不见的 OCR 文字"""

    covered = [
        c.style.invisible
        for c in characters
        if picture.left < c.left < picture.right and picture.bottom < c.middle < picture.top
    ]
    return sum(covered) > len(covered) / 2
