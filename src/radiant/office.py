from io import BytesIO
from zipfile import BadZipFile, ZipFile

from radiant import doc, docx, xlsx
from radiant.errors import DamagedError, UnsupportedError
from radiant.package import Package

OLE = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
"""旧版 Office 文件和有密码的文件的开头"""

ZIP = b"PK"
"""压缩包的开头, 新版 Office 文件都是压缩包"""

READERS = {"document": docx.read, "workbook": xlsx.read}
"""主部件的根元素说明是哪种文件"""


def read(data: bytes) -> str:
    """把 docx、doc 或 xlsx 读成 Markdown"""

    if data.startswith(OLE):
        return doc.read(data)

    try:
        archive = ZipFile(BytesIO(data))
    except BadZipFile as e:
        if data.startswith(ZIP):
            raise DamagedError("文件损坏或不完整") from e
        raise UnsupportedError("不是 Office 文件或 PDF") from e

    package = Package(archive)
    if package.root.tag not in READERS:
        raise UnsupportedError("不是 Word 或 Excel 文档")
    return READERS[package.root.tag](package)
