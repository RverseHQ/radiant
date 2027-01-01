from radiant import office, pdf
from radiant.errors import DamagedError, ReadError


def read(data: bytes) -> str:
    """把 Word、xlsx 或 PDF 读成 Markdown, 内容和人打开时看到的一致

    只会抛 ReadError, 分三种
    - EncryptedError: 有密码
    - UnsupportedError: 不是支持的格式
    - DamagedError: 内容读不通
    """

    is_pdf = b"%PDF-" in data[:1024]  # 有的 PDF 前面多了几个字节
    try:
        text = pdf.read(data) if is_pdf else office.read(data)
        return text.encode("utf-16-le", "surrogatepass").decode("utf-16-le", "ignore")  # 拆开的生僻字拼回去, 落单的一半看不见
    except ReadError:
        raise
    except Exception as e:  # 坏在哪里都有可能, 异常也就什么都有
        raise DamagedError(f"文件损坏: {e}") from e
