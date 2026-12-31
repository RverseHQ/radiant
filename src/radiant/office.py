from io import BytesIO
from zipfile import BadZipFile, ZipFile

from radiant import doc, docx, xlsx
from radiant.errors import ReadError
from radiant.package import Package

OLE = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
"""旧版 Office 文件和有密码的文件的开头"""

READERS = {"document": docx.read, "workbook": xlsx.read}
"""主部件的根元素说明是哪种文件"""


def read(data: bytes) -> str:
    """把 docx、doc 或 xlsx 读成 Markdown

    读不了就抛 ReadError
    """

    try:
        if data.startswith(OLE):
            return doc.read(data)
        package = Package(ZipFile(BytesIO(data)))
        if package.root.tag in READERS:
            return READERS[package.root.tag](package)
    except ReadError:
        raise
    except BadZipFile as e:
        raise ReadError("不是 Office 文件或 PDF, 或文件不完整") from e
    except Exception as e:  # 坏在哪里都有可能, 异常也就什么都有
        raise ReadError(f"文件损坏: {e}") from e
    raise ReadError("不是 Word 或 Excel 文档")
