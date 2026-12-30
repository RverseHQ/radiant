from radiant import office, pdf
from radiant.package import ReadError

__all__ = ["ReadError", "read"]


def read(data: bytes) -> str:
    """把 docx、xlsx 或 PDF 读成 Markdown, 内容和人打开时看到的一致

    读不了就抛 ReadError
    """

    is_pdf = b"%PDF-" in data[:1024]  # 有的 PDF 前面多了几个字节
    return pdf.read(data) if is_pdf else office.read(data)
