from radiant import docx
from radiant.rtf.package import Package


def read(data: bytes) -> str:
    """把 RTF 读成 Markdown, 先翻译成 docx 的样子, 再用 docx 的读法"""

    text = docx.read(Package(data))
    return text.encode("utf-16-le", "surrogatepass").decode("utf-16-le", "ignore")  # 拆开的生僻字拼回去, 落单的一半看不见
