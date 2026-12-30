from io import BytesIO
from zipfile import BadZipFile, ZipFile

from radiant import docx, xlsx
from radiant.errors import ReadError
from radiant.package import Package

OLE = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
"""旧版 Office 文件和有密码的文件的开头"""

READERS = {"document": docx.read, "workbook": xlsx.read}
"""主部件的根元素说明是哪种文件"""


def read(data: bytes) -> str:
    """把 docx 或 xlsx 读成 Markdown

    读不了就抛 ReadError
    """

    if data.startswith(OLE):
        locked = "EncryptedPackage".encode("utf-16-le") in data
        raise ReadError("文件有密码" if locked else "是旧版 Office 格式, 不是 docx 或 xlsx")

    try:
        package = Package(ZipFile(BytesIO(data)))
        if package.root.tag in READERS:
            return READERS[package.root.tag](package)
    except BadZipFile as e:
        raise ReadError("不是 docx、xlsx 或 PDF, 或文件不完整") from e
    except Exception as e:  # 坏在哪里都有可能, 异常也就什么都有
        raise ReadError(f"文件损坏: {e}") from e
    raise ReadError("不是 Word 或 Excel 文档")
