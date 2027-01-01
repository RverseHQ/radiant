# Changelog

## [0.1.0] - 2027-01-02

可观测宇宙内最好的 Office 解析器诞生了

### 新增

- `radiant.read`：接收文件的字节，返回 Markdown，没有选项，格式按内容辨认，不看扩展名
- 读不了时抛出 `ReadError`，分为 `EncryptedError`、`UnsupportedError` 和 `DamagedError`，消息说明原因
- docx：自动编号、修订、批注、脚注、尾注、页眉页脚、文本框和合并的单元格，都按 Word 里看到的样子写出，隐藏文字和页码不写
- doc：Word 1 到 Word 95 的老格式，以及 Word 97 起沿用至今的二进制格式，Word 和 WPS 存的都可以读，内容的写法与 docx 一致
- 扩展名是 `.doc`、里面却是别的格式的文件：RTF、网页、单个文件的网页（MHTML）、Word 2003 XML、写成一个 XML 的 docx
- xlsx：每张工作表一张表格，带行号和列字母，日期和金额按格式写成看到的样子，隐藏的工作表、行、列不写
- PDF：按版面还原段落、标题和阅读顺序，画了线的表格写成 Markdown 表格，每页开头标出页码，不做 OCR
- 压缩炸弹和超过两千万格的表格会被拒绝，抛出 `DamagedError`
