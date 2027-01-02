import re
from collections import Counter
from itertools import groupby

from radiant.pdf.glyphs import is_wide
from radiant.pdf.layout import Layouts
from radiant.pdf.lines import LABEL, Line
from radiant.pdf.paragraphs import Block, Paragraph
from radiant.pdf.tables import Table

type Look = tuple[float, bool, str]
"""字号、粗细、黑体楷体还是小标宋。雅黑多半是缺字体时顶替别的字体的, 不算黑体"""

UNTITLED = re.compile(r"[•●⚫◆▪➢❖·].*|(?!附|第)\w{1,12}[:：].*|.*[。；，：、.;,:]|.*。.*|[\W\d年月日]*")
"""不是标题的话: 列出的一项, “编号：”这样要填的项, 没说完的话, 句子, 日期"""

LISTED = 4
"""同样子的连着这么多个, 中间什么都没有, 是清单或联系方式。标题后面该有内容"""


def mark_headings(blocks: list[Block], layouts: Layouts) -> list[Block]:
    """标出各级标题。字大的套着字小的, 一样大的, 先出现的样子套着后出现的"""

    body = body_look(blocks)
    marked: list[Block] = []
    titles: list[tuple[tuple, list[Paragraph]]] = []
    for rank, run in groupby(blocks, key=lambda block: rank_of(block, body, layouts)):
        alike = list(run)
        if rank and len(alike) < LISTED:
            paragraphs = join_titles([block for block in alike if isinstance(block, Paragraph)], layouts)
            titles.append((rank, paragraphs))
            marked += paragraphs
        else:
            marked += alike

    order = sorted(dict.fromkeys(rank for rank, _ in titles), key=lambda rank: -rank[0][0])
    above: list[int] = []
    """现在套在哪几种样子里"""
    for rank, paragraphs in titles:
        here = order.index(rank)
        above = [*(other for other in above if other < here), here]
        for paragraph in paragraphs:
            paragraph.level = min(len(above), 6)
    return marked


def body_look(blocks: list[Block]) -> Look:
    """正文的样子: 写成句子的里面最常见的, 一句都没有的就是标题和表格, 看所有的字"""

    sentences = [line for b in blocks if isinstance(b, Paragraph) and b.text[-1] == "。" for line in b.lines if is_text(line)]
    looks: Counter[Look] = Counter()
    for line in sentences or [line for block in blocks for line in block.lines]:
        looks[look_of(line)] += len(line.text)
    return max(looks, key=lambda look: looks[look], default=(0.0, False, ""))


def rank_of(block: Block, body: Look, layouts: Layouts) -> tuple:
    """决定谁套着谁的样子, 比正文大的不看粗细和字体。不是标题就是空的"""

    if isinstance(block, Table) or not is_heading(block, body, layouts):
        return ()
    look = look_of(block.lines[0])
    return look[:1] if look[0] > body[0] else look, numbering(block.lines[0])


def is_heading(paragraph: Paragraph, body: Look, layouts: Layouts) -> bool:
    """比正文大、比正文粗, 或者换成了黑体、楷体、小标宋"""

    first = paragraph.lines[0]
    look = size, bold, kind = look_of(first)
    stands_out = size > body[0] or size == body[0] and (bold > body[1] or kind not in ("", body[2]))
    if not stands_out or UNTITLED.fullmatch(paragraph.text):
        return False
    layout = layouts[first]
    is_signature = first.left - layout.left >= layout.right - first.right + 3 * size  # 靠右的是落款
    return not is_signature and all(is_text(line) and look_of(line) == look for line in paragraph.lines)


def join_titles(paragraphs: list[Paragraph], layouts: Layouts) -> list[Paragraph]:
    """一个标题排成几行的接起来"""

    titles = paragraphs[:1]
    for paragraph in paragraphs[1:]:
        if is_same_title(titles[-1].lines[-1], paragraph.lines[0], layouts):
            titles[-1].lines += paragraph.lines
        else:
            titles.append(paragraph)
    return titles


def is_same_title(last: Line, line: Line, layouts: Layouts) -> bool:
    """都居中, 又紧挨着。有编号的是另一个标题, 西文的接起来会少空格, 都不接"""

    is_near = 0 < last.middle - line.middle < 2.5 * line.style.size
    is_centered = all(layouts[some].is_centered(some, line.style.size) for some in (last, line))
    return is_near and is_centered and not numbering(line) and (is_wide(last.text[-1]) or is_wide(line.text[0]))


def is_text(line: Line) -> bool:
    """不是图片、表格和目录"""

    return not line.is_alone and not line.cell and not line.is_contents


def look_of(line: Line) -> Look:
    kind = re.search("YaHei|雅黑|Hei|黑|Kai|楷|XBS|小标宋", line.style.font)
    return line.style.size, line.style.bold, kind[0] if kind else ""


def numbering(line: Line) -> str:
    """编号的样子, 比如“第三章”和“第十章”都是“第一章”, 没有编号就是空的"""

    label = LABEL.match(line.text)
    return re.sub(r"\d+", "1", re.sub("[一二三四五六七八九十百]+", "一", label[0])) if label else ""
