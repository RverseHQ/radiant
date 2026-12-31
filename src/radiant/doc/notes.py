from xml.etree.ElementTree import Element, SubElement

from radiant.doc.binary import block, number
from radiant.doc.story import Stories
from radiant.doc.text import Text

MARKS = {"footnotes": "footnote", "endnotes": "endnote", "comments": "comment"}
"""三种注和它们的标记"""


def read_notes(kind: str, text: Text, stories: Stories) -> Element:
    """一种注, 标记放进正文里"""

    authors = read_authors(text.table("comment_authors"))
    range_ends = read_range_ends(text)
    root = Element(kind)
    for n, (mark, about, place) in enumerate(zip(*text.places(f"{MARKS[kind]}_marks"), text.ranges(kind))):
        note = SubElement(root, "note", id=str(n))
        if kind == "comments":
            note.set("author", authors[number(about[20:22])])
            mark = min(mark, range_ends.get(about[26:], mark))
        stories.anchor(mark, Element(f"{MARKS[kind]}Reference", id=str(n)))
        stories.fill(note, *place)
    return root


def read_range_ends(text: Text) -> dict[bytes, int]:
    """每条批注划出的字到哪里为止, 改动过的文件里标记可能落在很后面, Word 看的是这里"""

    names = text.table("comment_range_names")[6:]
    ends, _ = text.places("comment_range_ends")
    _, ranges = text.places("comment_ranges")
    return {names[n * 12 + 4 : n * 12 + 8]: ends[number(about[:2])] for n, about in enumerate(ranges)}


def read_authors(data: bytes) -> list[str]:
    """写过批注的人"""

    names = []
    at = 0
    while at < len(data):
        name = block(data, at, unit=2)
        names.append(name.decode("utf-16-le", "replace"))
        at += 2 + len(name)
    return names
