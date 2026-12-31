from codecs import BOM_UTF8
from email import message_from_bytes


def split(data: bytes) -> list[tuple[bytes, str]]:
    """单个文件的网页是一封邮件, 网页、页眉页脚、图片等各是其中一段。返回其中各个网页的内容和声明的编码"""

    pages = []
    for part in message_from_bytes(data.removeprefix(BOM_UTF8).lstrip()).walk():
        content = part.get_payload(decode=True)
        if part.get_content_type() == "text/html" and isinstance(content, bytes):
            pages.append((content, part.get_content_charset("")))
    return pages
