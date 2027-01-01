import re
from codecs import BOM_UTF8, BOM_UTF16_BE, BOM_UTF16_LE
from io import BytesIO
from xml.etree.ElementTree import Element
from zipfile import BadZipFile, ZipFile

from radiant import doc, docx, html, rtf, xlsx
from radiant.docx import word2003
from radiant.errors import DamagedError, UnsupportedError
from radiant.html.charset import decode
from radiant.markdown import escape_start, inline
from radiant.package import Package, parse_xml

OLD = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1", *doc.WORD_2
"""旧版 Office 文件和有密码的文件的开头"""

WORD_MARKS = b"\xa5", b"\xa6"
"""各版 Word 自己存的正文, 第二个字节都是这样, 后一个是东亚版的 Word 6"""

RTF = b"{\\rt"
"""RTF 的开头"""

ZIP = b"PK"
"""压缩包的开头, 新版 Office 文件都是压缩包"""

MAC = b"\xfe\x37"
"""Mac 版 Word 4 和 5 文件的开头, 里面的数都是高位在前"""

HEAD = 1 << 16
"""看这么多就能认出是什么"""

XML = re.compile(rb"\s*(?:<[?!][^>]*>\s*)*<(?:[\w.-]+:)?(package|wordDocument)\b")
"""写成一个 XML 文件的 Word 文档的开头: 前者把各部件原样拼在一起, 后者是 Word 2003 的格式"""

CHINESE_XML = re.compile(rb"""<\?xml[^>]*encoding=["'](?:gbk|gb2312|gb18030)["'][^>]*>""", re.IGNORECASE)
"""声明成中文编码的 XML 的开头"""

HTML = re.compile(
    rb"\s*(?:<\?xml[^>]*>\s*(?=<!doctype html|<html)|(?=<[a-z!]))(?s:.*)<(?:!doctype html|html|head|body|table|script)\b",
    re.IGNORECASE,
)
"""网页的开头: 先得是个标签, 而且有 Word 靠它认出网页的几个标签之一"""

MHTML = re.compile(rb"\s*(?:[\w-]+:.*\n(?:[ \t].*\n)*)*?Content-Type:\s*(?:multipart/|text/html)", re.IGNORECASE)
"""单个文件的网页的开头: 一行行邮件头, 说里面有网页"""

HARMLESS = 64 << 20
"""压缩包里要看的部件展开后一共不到这么大, 就不管压缩得多厉害"""

MOST_TIMES = 200
"""更大的最多是压缩文件的这么多倍, 再多就是压缩炸弹。真实的文件最多五十几倍, 长字反复出现的大表七十倍, 炸弹有一千倍"""

READERS = {"document": docx.read, "workbook": xlsx.read}
"""主部件的根元素说明是哪种文件"""


class Unpacker:
    """从压缩包里取部件, 嵌在里面的整份文件也算在一起, 所以套着自己也停得下来"""

    def __init__(self, size: int) -> None:
        """size 是最外面的压缩文件的大小"""

        self.room = max(HARMLESS, size * MOST_TIMES)

    def open(self, archive: ZipFile, path: str) -> bytes:
        """一个部件"""

        size = archive.getinfo(path).file_size
        self.spend(size)
        with archive.open(path) as part:
            return part.read(size)  # 不写大小的话, 说小了的部件也会先整个展开

    def spend(self, size: int) -> None:
        """又多了这么多内容"""

        self.room -= size
        if self.room < 0:
            raise DamagedError("展开后太大, 像是压缩炸弹")


def read(data: bytes, unpacker: Unpacker | None = None) -> str:
    """把 Word 或 xlsx 读成 Markdown, .doc 里面实际是 RTF、网页或 XML 的也行"""

    if data.startswith(OLD):
        files = doc.open_files(data)
        main = files["worddocument"]
        return docx.read(doc.Package(files)) if main[1:2] in WORD_MARKS else read(main)  # Java 导出的常是把网页装进 .doc 的壳
    if data.startswith(RTF):
        return rtf.read(data)

    if data.startswith(MAC):
        raise UnsupportedError("是 Mac 版 Word 5 或更早的格式")

    head = data[:HEAD].removeprefix(BOM_UTF8).lstrip(BOM_UTF16_LE + BOM_UTF16_BE).replace(b"\0", b"")  # 双字节的字, 一半是 0
    if kind := XML.match(head):
        root = parse_xml(readable(data))
        return docx.read(word2003.Package(root)) if kind[1] == b"wordDocument" else read_package(flat_package(root))
    if HTML.match(head):
        return html.read(data)
    if MHTML.match(head):
        return html.read_mhtml(data)

    return read_package(unzip(data, unpacker))


def unzip(data: bytes, unpacker: Unpacker | None) -> Package:
    """打开一个压缩包, 嵌在正文里的整份文件先读成 Markdown"""

    try:
        archive = ZipFile(BytesIO(data))
    except BadZipFile as e:
        if data.startswith(ZIP):
            raise DamagedError("文件损坏或不完整") from e
        raise UnsupportedError("不是 Office 文件或 PDF") from e

    unpacker = unpacker or Unpacker(len(data))
    package = Package(archive.NameToInfo, lambda path: parse_xml(unpacker.open(archive, path)))
    chunks = {name: path for name, (kind, path) in package.linked.items() if kind == "aFChunk"}
    texts: dict[str, str] = {}
    for element in package.root.iter("altChunk") if chunks else ():
        path = chunks[element.attrib["id"]]
        if path not in texts:
            texts[path] = read_chunk(unpacker.open(archive, path), unpacker)
        element.text = texts[path]
        unpacker.spend(len(texts[path]) * 4)  # 一个字最多占四个字节
    return package


def read_chunk(data: bytes, unpacker: Unpacker) -> str:
    """嵌在正文里的整份文件, Word 打开时才并进来, 可以是它认识的任何格式, 都不是就是纯文本"""

    try:
        return read(data, unpacker)
    except UnsupportedError:
        return "\n\n".join(escape_start(inline(line)) for line in decode(data).splitlines())


def read_package(package: Package) -> str:
    """由很多部件拼成的文件"""

    if package.root.tag not in READERS:
        raise UnsupportedError("不是 Word 或 Excel 文档")
    return READERS[package.root.tag](package)


def readable(data: bytes) -> bytes:
    """标准库的 XML 解析器不认识中文编码, 先换成 UTF-8"""

    declared = CHINESE_XML.match(data)
    return data[declared.end() :].decode("gb18030", "replace").encode() if declared else data


def flat_package(root: Element) -> Package:
    """各部件依次写在一个 XML 里, 图片等不是 XML 的部件用不到"""

    parts = {part.attrib["name"].lstrip("/"): part.find("xmlData") for part in root}
    contents = {path: content[0] for path, content in parts.items() if content is not None}
    return Package(contents, contents.__getitem__)
