from codecs import BOM_UTF8
from email import message_from_bytes


def split(data: bytes) -> list[bytes]:
    """单个文件的网页是一封邮件, 网页、页眉页脚、图片等各是其中一段, 只要其中的各个网页"""

    parts = message_from_bytes(data.removeprefix(BOM_UTF8).lstrip()).walk()
    pages = [part.get_payload(decode=True) for part in parts if part.get_content_type() == "text/html"]
    return [page for page in pages if isinstance(page, bytes)]
