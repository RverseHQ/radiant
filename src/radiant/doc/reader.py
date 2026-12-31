from radiant import docx
from radiant.doc.package import Package


def read(files: dict[str, bytes]) -> str:
    """把 .doc 里的各个文件读成 Markdown, 先翻译成 docx 的样子, 再用 docx 的读法"""

    text = docx.read(Package(files))
    return text.encode("utf-16-le", "surrogatepass").decode("utf-16-le", "replace")  # 拆开的生僻字拼回去
