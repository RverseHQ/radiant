from io import BytesIO
from zipfile import BadZipFile, ZipFile

from radiant import doc, docx, rtf, xlsx
from radiant.errors import DamagedError, UnsupportedError
from radiant.package import Package

OLD = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1", b"\xdb\xa5", b"\x9b\xa5"
"""旧版 Office 文件和有密码的文件的开头, 后两个是 Word 2 和 Word 1"""

RTF = b"{\\rt"
"""RTF 的开头"""

ZIP = b"PK"
"""压缩包的开头, 新版 Office 文件都是压缩包"""

MAC = b"\xfe\x37"
"""Mac 版 Word 4 和 5 文件的开头, 里面的数都是高位在前"""

READERS = {"document": docx.read, "workbook": xlsx.read}
"""主部件的根元素说明是哪种文件"""


def read(data: bytes) -> str:
    """把 docx、doc、rtf 或 xlsx 读成 Markdown"""

    if data.startswith(OLD):
        return doc.read(data)
    if data.lstrip().startswith(RTF):
        return rtf.read(data)

    if data.startswith(MAC):
        raise UnsupportedError("是 Mac 版 Word 5 或更早的格式")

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
