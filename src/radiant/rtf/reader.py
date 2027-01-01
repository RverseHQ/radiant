from radiant import docx
from radiant.rtf.package import Package


def read(data: bytes) -> str:
    """把 RTF 读成 Markdown, 先翻译成 docx 的样子, 再用 docx 的读法"""

    return docx.read(Package(data))
