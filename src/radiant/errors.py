class ReadError(Exception):
    """文件读不了, 消息说明原因"""


class EncryptedError(ReadError):
    """有密码"""


class UnsupportedError(ReadError):
    """不是支持的格式, 包括 Mac 版 Word 5 和 .xls"""


class DamagedError(ReadError):
    """是支持的格式, 但内容读不通"""
