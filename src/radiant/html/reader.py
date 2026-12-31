from radiant import docx
from radiant.errors import UnsupportedError
from radiant.html.charset import decode
from radiant.html.mhtml import split
from radiant.html.package import Package


def read(data: bytes) -> str:
    """把网页读成 Markdown, 先翻译成 docx 的样子, 再用 docx 的读法"""

    return docx.read(Package(decode(data), []))


def read_mhtml(data: bytes) -> str:
    """把存成单个文件的网页读成 Markdown"""

    pages = [decode(*page) for page in split(data)]
    if not pages:
        raise UnsupportedError("是邮件, 里面没有网页")
    return docx.read(Package(pages[0], pages[1:]))
