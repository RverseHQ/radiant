# 样本

`samples/` 里每份文件旁边的同名 `.md` 是人用 Office 打开看到的样子, `test_samples.py` 逐份读, 逐字比。读不了的放在它该抛的错误的目录里。

加一份样本: 放进对应的目录, 写好 `.md`, 在下面加一行, 说清它有什么别的样本没有的东西。说不出就不要加。

## 来源和许可

| 来源 | 许可 |
| --- | --- |
| POI: [apache/poi](https://github.com/apache/poi) 的 `test-data/document/` | Apache-2.0, 见 [许可](licenses/Apache-2.0.txt) 和 [声明](licenses/POI-NOTICE.txt) |
| Tika: [apache/tika](https://github.com/apache/tika) 各模块的 `test-documents/` | Apache-2.0, 见 [许可](licenses/Apache-2.0.txt) 和 [声明](licenses/Tika-NOTICE.txt) |
| LibreOffice: [LibreOffice/core](https://github.com/LibreOffice/core) 的 `sw/qa/` | [MPL-2.0](licenses/MPL-2.0.txt) |
| OPF: [openpreserve/format-corpus](https://github.com/openpreserve/format-corpus) | CC0 |
| 自造 | 和仓库相同, MIT |
| 脱敏: 真实文件, 字、数字、图片、作者、时间都已随机替换或清空, 只剩结构 | 和仓库相同, MIT |

公开来源的文件除了注明的, 只改了名字; `.doc` 属性里的作者和公司换成了等长的 x。

## Word 97 之后的 .doc

| `doc/` | 只有它有的 | 来源 |
| --- | --- | --- |
| 快速保存.doc | 正文由 34 段拼成, 顺序打乱, 改过的设置记在分段表里 | POI `rasp.doc`, 去掉了没引用的内容和图片 |
| 流名小写.doc | 流的名字是小写的 `worddocument` | POI `47950_lower.doc` |
| 脚注尾注批注.doc | 三种注都有, 其中批注标在段首 | POI `footnote.doc` |
| 批注套批注.doc | 一条批注划的字里还有另一条 | LibreOffice `comments-nested.doc` |
| 合并单元格.doc | 横着合并, 竖着合并, 各行列数不同 | POI `table-merges.doc` |
| 嵌套表格.doc | 格里还有表, 里面那张各行的列边对不齐 | LibreOffice `tdf106799.doc` |
| 合并格里的编号.doc | 被合并的格也带编号, 不能算数 | LibreOffice `tdf49102_mergedCellNumbering.doc` |
| 改写列表格式.doc | 同一个列表改写编号格式和起始值, 跳级, 编号里夹着文字 | Tika `testWORD_override_list_numbering.doc` |
| 表单域.doc | 老式复选框和文本框, 勾没勾存在数据流里 | LibreOffice `fdo53985.doc`, 去掉了没引用的内容和图片 |
| 浮动图片.doc | 图片锚在正文里, 内容在正文流的末尾 | Tika `testWORD_1img.doc`, 去掉了没引用的内容和图片 |
| 文本框和图形.doc | 图形和文本框锚在页眉里 | LibreOffice `n325936.doc` |
| 嵌入对象.doc | 嵌入对象只显示图标 | Tika `testWORD_embedded_rtf.doc` |
| 隐藏文字.doc | 段落和格里大半的字都隐藏着 | LibreOffice `tdf102334.doc` |
| 可选连字符.doc | 平时看不见的可选连字符 | Tika `testOptionalHyphen.doc` |
| 希伯来文.doc | 从右往左的字和括号, 版本号是 0xC2 | LibreOffice `tdf121110_absJustify.doc`, 路径和人名换成了 x |
| 目录.doc | 目录域里套着超链接域和页码域 | LibreOffice `mw00_table_of_contents_templates.doc`, 去掉了没引用的内容和图片 |
| 每节页眉不同.doc | 第二节的首页页眉写在第一节里, 第一节自己没启用 | LibreOffice `fdo56513.doc` |
| 设置表残缺.doc | 单字节和双字节的字混着存, 有的设置表是空的, Word 照样打开 | Tika `testException2.doc`, 路径和人名换成了 x |
| 希腊字母用符号字体.doc | μ 是用 Symbol 字体插入的符号 | POI `61586.doc` |
| 真实-嵌套表格.doc | 合并的格里套着整张表, 大纲级别设在段落上 | 脱敏 |
| 真实-表格和删除线.doc | 划掉的字有的跟着样式, 有的和样式相反, 表格有十列以上 | 脱敏 |
| 真实-修订.doc | 文字的设置太长, 放在数据流里 | 脱敏 |
| 真实-页眉里的浮动图.doc | 图锚在页眉里, 段落的标题级别直接设在段落上 | 脱敏 |
| 真实-文本框.doc | 正文里的文本框, 八条批注, 有的批注划在删掉的字上 | 脱敏 |

## Word 95 和更早的 .doc

| `old/` | 只有它有的 | 来源 |
| --- | --- | --- |
| Word6-简体中文.doc | 文字按代码页 936 存 | LibreOffice `ooo17498-3.doc` |
| Word6-繁体中文.doc | 文字按代码页 950 存 | LibreOffice `ooo17498-4.doc` |
| Word6-韩文.doc | 文字按代码页 949 存 | LibreOffice `ooo17498-2.doc` |
| Word6-捷克文.doc | 单字节的字, 代码页由字体决定 | POI `Bug60936.doc` |
| Word95-多级编号.doc | 没有列表表, 编号写在段落设置里 | LibreOffice `tdf150197_anlv2ListFormat.doc`, 路径和人名换成了 x |
| Word6-多节.doc | 分节符 | POI `Word6_sections.doc` |
| Word2.doc | 不是复合文件, 项目符号是 SYMBOL 域 | OPF `NEWSSLID.DOC` |
| Word1.doc | Word 1, 样式表和 Word 2 不同 | LibreOffice `ooo40683-1-WW1.doc` |

## docx

| `docx/` | 只有它有的 | 来源 |
| --- | --- | --- |
| 文字.docx | 删除线的各种来源, 符号字体, 换行, 老式域, 要转义的字 | 自造 |
| 编号.docx | 多级编号的起始, 重新开始, 改写, 删掉的段落占不占号 | 自造 |
| 样式里的编号.docx | 编号写在样式里, 样式和直接设置冲突, 修订加上或去掉编号 | 自造 |
| 编号数字的写法.docx | 罗马, 字母, 中文, 圈码, 天干各从哪里开始变样 | 自造 |
| 少见的编号数字.docx | `01`, `㈠`, `⒈`, 九十以上的罗马数字 | 自造 |
| 没写保留空白.docx | 没写 `xml:space`, 首尾的空白不算 | 自造 |
| 换行写在字里.docx | 换行直接写在 `w:t` 中间, 套模板导出的文件常这样 | 自造 |
| 下拉表单域.docx | 老式下拉框, 选中的一项存在域开头里 | 自造 |
| 隐藏的段落.docx | 整段隐藏, 只隐藏文字, 只隐藏段落标记, 编号各怎么算 | 自造 |
| 没绑定到级别的样式.docx | 样式指向一个列表, 列表的这一级却绑给了别的样式 | 自造 |
| 改写编号格式.docx | 列表整级换掉格式后从几开始 | 自造 |
| 没定义的编号级别.docx | 用到的级别没有定义 | 自造 |
| 符号.docx | 符号字体设在不同位置时哪些字算符号 | 自造 |
| 符号字体写在样式里.docx | 符号字体由文字样式指定 | 自造 |
| 表格.docx | 合并, 嵌套, 隐藏行, 带修订的行, 格里的编号 | 自造 |
| 老式横向合并.docx | 用 `hMerge` 合并, 被盖住的格还留着字 | 自造 |
| 格外面套控件.docx | 内容控件包着整个格和整行 | 自造 |
| 注和批注.docx | 自定义的脚注符号, 批注的回复和已解决, 空的脚注 | 自造 |
| 页眉页脚.docx | 首页, 奇偶页, 第二节各不相同, 页码不写 | 自造 |
| 图形.docx | 文本框, 艺术字, 浮动图片, 格里的文本框 | 自造 |
| 控件和版式.docx | 勾选框, 下拉, 注音, 带圈字符, 首字下沉, 双行合一 | 自造 |
| 公式.docx | 十二种公式结构 | 自造 |
| 图表和智能图形.docx | 图表, SmartArt | 自造 |
| 注音里的删除线.docx | 删除线从注音前跨到后面 | 自造 |
| 多余的域结尾.docx | 域只有结尾没有开头 | 自造 |
| 没结束的域.docx | 域没有结尾, 后面的段落不能丢 | 自造 |
| 没有结果的域.docx | 缺分界或缺代码的域 | 自造 |
| 样式绕圈.docx | 两个样式互相继承 | 自造 |
| 指向空的编号.docx | 列表引用的系列没有定义, 或列表自己就没有定义 | 自造 |
| 严格版.docx | 严格版 OOXML, 命名空间和关系的地址都不同 | 自造 |
| 带宏.docm | 主部件的类型是带宏的文档 | 自造 |
| 空文档.docx | 一个字也没有 | 自造 |
| 页眉种类写错.docx | 页眉的种类写成规范里没有的 `odd` | POI `60293.docx` |
| 真实-修订和多节.docx | WPS 存的, 十三节, 几百处增删, 目录, 页脚的页码在文本框里 | 脱敏 |

## xlsx

| `xlsx/` | 只有它有的 | 来源 |
| --- | --- | --- |
| 台账.xlsx | 合并格, 筛选, 批注和线程批注, 图片, 图表, 隐藏的行列和工作表 | 自造 |
| 数字格式.xlsx | 日期, 数字, 文本的上百种格式 | 自造 |
| 内置格式.xlsx | 只写编号不写格式串的内置格式 | 自造 |
| 别的软件存的.xlsx | 没有格的位置, 没有字体, 注音, 行内字符串, 没存结果的公式 | 自造 |
| 严格版-筛选分组.xlsx | 严格版, 日期存成 ISO 文字, 筛选和折叠的行 | 自造 |
| 从1904年数日期.xlsx | 日期从 1904 年数起 | 自造 |
| 真实-格里部分划掉.xlsx | 一格的字分成几段, 有的划掉, 大片合并的格, 整行设了格式 | 脱敏 |
| 真实-字写在格里.xlsx | 导出工具写的, 四张表, 字直接写在格里, 没有共享字符串 | 脱敏 |

## RTF

| `rtf/` | 只有它有的 | 来源 |
| --- | --- | --- |
| Word另存-注和批注.rtf | Word 自己存的 RTF, GBK 双字节, 三种注 | 自造 |
| Word另存-表格.rtf | Word 自己存的合并, 嵌套和带修订的表格 | 自造 |
| Word另存-编号.rtf | 列表表和每段自带的编号文字都有 | 自造 |
| 日文.rtf | 代码页 932, `\uc2` | Tika `testRTF-ms932.rtf` |
| 繁体编号文字.rtf | 编号格式里夹着双字节的字, 占位符的位置按字节数 | LibreOffice `cp950listleveltext3.rtf` |
| 中欧字符.rtf | 捷克文的字体用代码页 1250, 文件头写的却是 1252 | Tika `testRTFWordPadCzechCharacters.rtf` |
| 脚注沿用外面的字符集.rtf | 俄文直接写成高位字节, 脚注里没有再设字体 | LibreOffice `substream-reusing-parent-encoding.rtf` |
| DOS字符集.rtf | `\pca`, 代码页 850 | LibreOffice `fdo85889-pca.rtf` |
| 替代字是转义.rtf | `\u` 后面要跳过的替代字写成 `\'7d` | LibreOffice `fdo64671.rtf` |
| 重复的替代字.rtf | `\uc` 在组里改变, 跳错了字会重复 | Tika `testRTFUnicodeUCNControlWordCharacterDoubling.rtf` |
| 生僻字.rtf | 一个字拆成两个负的 `\u` | Tika `testRTFUnicodeGothic.rtf` |
| 转义的回车.rtf | `\'0d` 和 `\'0a` 也结束段落 | LibreOffice `hexcrlf.rtf` |
| 二进制数据.rtf | `\bin` 后面的字节不能当 RTF 读 | LibreOffice `bin-skipping.rtf` |
| 修订.rtf | `\deleted` 和 `\revised` | LibreOffice `redline-insdel.rtf` |
| 批注.rtf | 批注没有划定范围, 有两段 | LibreOffice `tdf94377.rtf` |
| 写字板项目符号.rtf | 没有列表表, 符号写在 `\pntext` 里 | LibreOffice `tdf104085.rtf` |
| 编号改写起始值.rtf | 只改第二级的起始值 | LibreOffice `num-override-start.rtf` |
| 编号后面跟什么.rtf | 编号后面是制表符, 空格, 或什么都没有 | LibreOffice `levelfollow.rtf` |
| 竖向合并.rtf | `\clvmgf` 和 `\clvmrg` | LibreOffice `tdf112507.rtf` |
| 各行列数不同.rtf | 每行自己定义列, 有的只有一列 | LibreOffice `tdf105852.rtf` |
| 只定义一次的行.rtf | 后面的行没有 `\trowd`, 沿用上一行 | LibreOffice `tdf167185.rtf` |
| 嵌套表格和文本框.rtf | 格里有表, 表里有文本框, 文本框里又有表 | LibreOffice `tdf173698-shape-in-explicit-nested-parent-table.rtf` |
| 页眉里的图形.rtf | 页眉页脚的表格里放着文本框 | LibreOffice `tdf167713-shapetext.rtf` |
| 老式文本框.rtf | Word 6 的 `\do` 图形 | LibreOffice `tdf91074.rtf` |
| 域的结果跨段.rtf | 超链接的结果里有分段 | Tika `testRTF_parInsideHyperlink.rtf` |
| 邮件正文.rtf | Outlook 从 HTML 转来的, 代码页 65001, 标签放在 `\htmltag` 里 | Tika `testRTFTIKA_1713.rtf` |
| 公式对象.rtf | 嵌入对象和它的图片只算一张图 | LibreOffice `mathtype.rtf` |
| 隐藏的换行.rtf | 换行带着隐藏设置 | LibreOffice `hidden-linebreaks.rtf` |

## 网页和 MHTML

| `html/` | 只有它有的 | 来源 |
| --- | --- | --- |
| Word另存-编号.htm | 编号的字放在条件注释里 | 自造 |
| Word另存-表格.htm | rowspan, colspan, 嵌套, 隐藏的行, 修订 | 自造 |
| Word另存-注和批注.mht | 单个文件网页, quoted-printable, 注在同一页的末尾 | 自造 |
| Mac版Word存的.mht | Mac 版 Word 存的, 换行和字符集不同 | OPF `lorem-ipsum.mht` |
| 系统导出-gb2312.doc | 网页系统导出的写法, 声明 gb2312 却有 GBK 才有的字 | 自造 |
| 系统导出-只有表格.doc | 没有 html 和 body, 格和行都不写结束标签 | 自造 |
| 系统导出-手拼的mht.doc | 后台自己拼的 MHTML, 图片是另一个部分 | 自造 |

## 单个 XML 文件

| `xml/` | 只有它有的 | 来源 |
| --- | --- | --- |
| Word2003-编号.doc | Word 2003 XML, 列表的定义和 docx 不同 | 自造 |
| Word2003-表格.doc | Word 2003 XML, 表格外面套着分节元素 | Tika `testWORDML_tableInsideParagraph.doc` |
| 单文件OOXML-页眉页脚.xml | 所有部件放在一个 XML 里, 图片是 base64 | 自造 |

## PDF

都是自造的: 直接写出来的 PDF, 内容是编的, 没有嵌入真的字体, 除了扫描件里的图都没有压缩, 可以用文本编辑器打开看。

| `pdf/` | 只有它有的 |
| --- | --- |
| 跨页的段落隔着脚注.pdf | 段首不缩进, 只能看下一个词放不放得下来分段; 一段写到下一页, 中间隔着脚注和页码 |
| 公文的标题清单和抄送.pdf | 标题排成两行, 大字的清单不是标题, 抄送的单位两边都缩进, 要按它自己的宽度接 |
| 两栏左右错开.pdf | 左右两栏的行高低对不上, 一段从左栏底下接到右栏顶上 |
| 英文换行和格里拆开的长词.pdf | 换行处没画空格, 接回来要补上; 格里放不下的长词从中间断开, 不能补 |
| 拉开的字和真的空格.pdf | 分散对齐拉开的字不是空格; 压得很窄, 单独画的空格是; 没画但离得远的也是 |
| 上标.pdf | 数字的上标写成 10⁶, 注的标记和下标照常写, 都不自成一行 |
| 页眉页脚和像页码的正文.pdf | 页脚里夹着页码, 有一页换了边距, 正文最后一行光是一个数 |
| 附件里一样的空白样表.pdf | 前后两页同一个地方有一样的表, 不是页眉页脚; “附件1”“附件2”每页加一, 不是页码 |
| 铺满的水印压着正文.pdf | 斜着铺满一页, 上下左右离得很近, 全文只写一次 |
| 横的水印先落在空白处.pdf | 第一页看不出是水印, 看到第二页才知道, 要回头重读 |
| 图片水印和插图.pdf | 两页都有的淡色大图是水印, 不是扫描件; 插图上也写着字, 但要留在原处 |
| 画成曲线的水印.pdf | Word 导出的水印没有字, 只有浅色的曲线 |
| 合并的格.pdf | 横着合并, 竖着合并, 每格的线各画各的 |
| 三线表.pdf | 只画三条横线, 有空着的格 |
| 跨页的表格没有重印表头.pdf | 第一行的字体和下面不同, 后一页补上; 另一张的第一行和下面一样, 不补 |
| 分页拆开的行和重印的表头.pdf | 一行的后半截在下一页, 排在重印的表头下面, 要并回前一页 |
| 给正文镶边的表格.pdf | 每页一个大框, 里面是正文, 段落跨页 |
| 缩印的大表.pdf | 字只有三磅, 行高比平常当作一条线的距离还小 |
| 转着倒着和套在组里画的页.pdf | 整页转了九十度画, 字号和矩阵都是负的, 表格在放大又挪动过的组里 |
| 看不见的字.pdf | 白纸上的白字和剪掉的字不写, 黑底上的白字要写; 切成两半的, 为加粗重复画的只写一次 |
| 表单里填的字和批注框.pdf | 表单只存了填的值, 没存样子; 批注框里的字要写, 圈出来的框不能当成表格的线 |
| 打印机改名字体里的勾选框.pdf | 字体改名叫 `CIDFont+F1`, 真名 Wingdings 只在嵌入的字体里。字形是自己画的 |
| 乱码字体整页写成图片.pdf | 字体说错了各是什么字, 占了一整页的写成图片, 零星几个的写 `�` |
| 扫描件盖着OCR字层.pdf | 盖着看不见的字的扫描页只写字, 没盖的写成图片 |
| 坏了一页.pdf | 第二页打不开, 前后两页照常读 |

## 有密码, 抛 `EncryptedError`

| `EncryptedError/` | 只有它有的 | 来源 |
| --- | --- | --- |
| RC4.doc | Word 97 的 RC4 加密 | Tika `testWORD_protected_passtika.doc` |
| CryptoAPI.doc | Word 2002 起的 CryptoAPI 加密 | POI `password_password_cryptoapi.doc` |
| 有密码.docx | 加密后的 docx 外面是复合文件 | POI `bug53475-password-is-pass.docx` |
| 需要密码.pdf | PDF 自己的加密, RC4 128 位 | 自造 |
| 权限管理.doc | 看得到的只有一段提示, 正文在加密的流里 | Tika `testWORD_protected_drm.doc`, 清空了提示以外的流 |

## 不是支持的格式, 抛 `UnsupportedError`

| `UnsupportedError/` | 只有它有的 | 来源 |
| --- | --- | --- |
| WordPerfect.doc | 扩展名是 .doc, 是 WordPerfect 5.1 | OPF `testWordPerfect_51_52.doc` |
| Works.wps | 复合文件, 里面没有 Word 文档 | Tika `testWORKSWordProcessor3.0.wps` |
| 纯文本.doc | 扩展名是 .doc 的纯文本 | 自造 |
| 旧版表格.xls | 旧版 Excel | 自造 |
| 二进制表格.xlsb | 也是压缩包, 但部件是二进制的 | 自造 |
| 普通压缩包.zip | 压缩包里不是 Office 文件 | 自造 |
| 空文件.doc | 一个字节也没有 | 自造 |

## 读不通, 抛 `DamagedError`

| `DamagedError/` | 只有它有的 | 来源 |
| --- | --- | --- |
| 不完整.docx | 没下载完, 压缩包缺了结尾 | POI `truncated62886.docx` |
| 正文坏了.docx | 压缩包完整, 正文解压不出来 | 自造 |
| 分段表坏了.doc | 复合文件完整, Word 也打不开 | POI `Bug48075.doc` |
