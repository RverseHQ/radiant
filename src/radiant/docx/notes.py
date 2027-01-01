from collections import Counter
from xml.etree.ElementTree import Element

from radiant.docx.fields import without_unfinished
from radiant.docx.numerals import roman
from radiant.markdown import NOTE
from radiant.package import Parts


class Notes:
    """脚注、尾注和批注: 正文里只有标记, 内容另写一行"""

    def __init__(self, package: Parts) -> None:
        kinds = {"footnoteReference": "footnotes", "endnoteReference": "endnotes", "commentReference": "comments"}
        self.contents = {
            tag: {note.get("id"): note for note in without_unfinished(package.part(kind))} for tag, kind in kinds.items()
        }
        self.counts: Counter[str] = Counter()
        self.nearby: list[str] = []
        """脚注和批注, 写在所在的段落或表格后面"""
        self.at_end: list[str] = []
        """尾注, 写在文末"""

    def take(self, mark: Element) -> Element:
        """取走标记指向的内容。只给一次, 坏文件里的注互相套着也停得下来"""

        note = self.contents[mark.tag][mark.get("id")]
        content = Element("content")
        content.extend(note)
        del note[:]
        return content

    def add(self, mark: Element, text: str) -> str:
        """记下一条注, 返回正文里的标记"""

        self.counts[mark.tag] += 1
        n = self.counts[mark.tag]
        lines = self.nearby
        match mark.tag:
            case "footnoteReference":
                label = str(n)
            case "endnoteReference":
                label = roman(n).lower()
                lines = self.at_end
            case _:
                label = f"批注{n}"
                text = f"{self.contents[mark.tag][mark.get('id')].get('author')}：{text}"
        lines.append(f"[^{label}]: {text}")
        return f"{NOTE}{label}]"

    def take_nearby(self) -> list[str]:
        """取走刚读完的段落或表格里的注"""

        lines, self.nearby = self.nearby, []
        return lines
