from xml.etree.ElementTree import Element, SubElement

from radiant.doc.binary import number
from radiant.doc.story import Stories
from radiant.doc.word97 import Word97

MARKS = {"footnotes": "footnote", "endnotes": "endnote", "comments": "comment"}
"""三种注和它们的标记"""


def read_notes(kind: str, word: Word97, stories: Stories) -> Element:
    """一种注, 标记放进正文里"""

    authors = word.authors()
    range_ends = read_range_ends(word)
    root = Element(kind)
    for n, (mark, about, place) in enumerate(zip(*word.places(f"{MARKS[kind]}_marks"), word.ranges(kind))):
        note = SubElement(root, "note", id=str(n))
        if kind == "comments":
            note.set("author", authors[number(about[word.AUTHOR_AT :][:2])])
            mark = min(mark, range_ends.get(about[-4:], mark))
        stories.anchor(mark, Element(f"{MARKS[kind]}Reference", id=str(n)))
        stories.fill(note, *place)
    return root


def read_range_ends(word: Word97) -> dict[bytes, int]:
    """每条批注划出的字到哪里为止, 改动过的文件里标记可能落在很后面, Word 看的是这里"""

    names = word.table("comment_range_names")[6:]
    ends, _ = word.places("comment_range_ends")
    _, ranges = word.places("comment_ranges")
    return {names[n * 12 + 4 : n * 12 + 8]: ends[number(about[:2])] for n, about in enumerate(ranges)}
