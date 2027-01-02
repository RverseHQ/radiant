from radiant.pdf.page import Box, Page, Picture

ICON = 12
"""比一个字还小的图多半是装饰"""

SHEET = 0.8
"""图的宽和高都超过页宽的这么多, 就是一整页, 不是印章、插图和水印"""

WRITTEN = 0.1
"""图上的字占了这么大地方, 图里就不会另有内容。一页正文占三成"""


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
    return [p for p in pictures if min(p.width, p.height) > ICON and not _is_scan(p, page)]


def _is_scan(picture: Box, page: Page) -> bool:
    """上面盖了看不见的 OCR 文字, 或者图有一页大, 又写满了看得见的字"""

    covered = [c for c in page.characters if picture.left < c.left < picture.right and picture.bottom < c.middle < picture.top]
    is_sheet = min(picture.width, picture.height) > page.width * SHEET
    written = sum(c.width * c.style.size for c in covered)
    return (
        sum(c.style.invisible for c in covered) > len(covered) / 2
        or is_sheet
        and written > picture.width * picture.height * WRITTEN
    )
