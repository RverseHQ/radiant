from xml.etree.ElementTree import Element, SubElement

from radiant.rtf.fonts import WESTERN, Fonts

SWITCHES = {"strike": "strike", "v": "vanish", "caps": "caps", "scaps": "smallCaps"}
"""影响读出什么的文字设置, 不写参数就是打开"""

REVISIONS = {"deleted": "del", "revised": "ins"}
"""修订标记。Word 不理 \\deleted0, 要出了组或遇到 \\plain 才结束"""

ELEMENTS = {"tab": "tab", "\t": "tab", "line": "br", "page": "br", "column": "br", "_": "noBreakHyphen", "chftn": "footnoteRef"}
"""有自己的元素的字"""

CHARACTERS = {
    "~": "\xa0",
    "emdash": "—",
    "endash": "–",
    "emspace": "\u2003",
    "enspace": "\u2002",
    "qmspace": "\u2005",
    "bullet": "•",
    "lquote": "‘",
    "rquote": "’",
    "ldblquote": "“",
    "rdblquote": "”",
}
"""用控制字写的字"""

CONTROLS = dict.fromkeys(range(32)) | {9: "\t"} | dict.fromkeys(range(10, 15), " ")
"""XML 里不会有的字, 用编码写的换行和分页当成空格"""


class Text:
    """正在写的一段里的字, 样子相同的放在同一个 run 里"""

    def __init__(self, fonts: Fonts) -> None:
        self.fonts = fonts
        self.look: dict[str, int] = {}
        """现在的字的样子"""
        self.fallback = 1
        """每个 \\u 后面跟着几个给老软件看的字"""
        self.skipping = 0
        """还要跳过几个给老软件看的字"""
        self.half = b""
        """双字节的字刚读了一半"""
        self.code: str | None = None
        """正在读的域的代码, 不在读就是空的"""
        self.paragraph = Element("p")
        self.run: Element | None = None
        self.run_look: dict[str, int] = {}

    def read(self, name: str, number: int | None) -> bool:
        """一个控制字, 不管文字的不读, 返回 False"""

        match name:
            case _ if name in SWITCHES:
                self.look[SWITCHES[name]] = 1 if number is None else number
            case "super" | "sub" | "nosupersub":
                self.look["raised"] = name == "super" and number != 0
            case "striked":
                self.look["dstrike"] = number or 0
            case _ if name in REVISIONS:
                self.look[name] = 1
            case "f":
                self.look["font"] = self.look["western_font"] = number or 0
            case "font" | "western_font":
                self.look[name] = number or 0
            case "plain":
                self.look = {}
            case "u":
                self.write(chr((number or 0) & 0xFFFF))
                self.skipping = self.fallback
            case "uc":
                self.fallback = number or 0
            case _ if name in ELEMENTS:
                self.add(Element(ELEMENTS[name]))
            case _ if name in CHARACTERS:
                self.write(CHARACTERS[name])
            case _:
                return False
        return True

    def write_bytes(self, data: bytes) -> None:
        """写下一串字, 用什么编码看字体"""

        font = self.fonts.find(self.look.get("font"))
        data, self.half = self.half + data, b""
        half = b""
        try:
            text = data.decode(font.codec)
        except UnicodeDecodeError as e:
            if e.start == len(data) - 1:  # 双字节的字可能拆在两组里, 留着等另一半
                data, half = data[:-1], data[-1:]
            text = data.decode(font.codec, "replace").replace("\ufffd", "?")
        self.write(text)
        self.half = half

    def write(self, text: str) -> None:
        """写下一串字"""

        text = text.translate(CONTROLS)
        if text:
            element = Element("t" if self.code is None else "instrText")
            element.text = text
            self.add(element)
            if self.code is not None:
                self.code += text

    def add(self, element: Element) -> Element:
        """按现在的样子放下一个元素"""

        self.open_run().append(element)
        return element

    def open_run(self) -> Element:
        """现在的样子的 run, 样子变了就另起一个"""

        self.give_up_half()
        if self.run is None or self.look != self.run_look:
            parent = SubElement(self.paragraph, "del") if "deleted" in self.look else self.paragraph
            self.run = SubElement(parent, "r")
            self.run_look = self.look.copy()
            about = self.add_look(self.run)
            fonts = [self.fonts.find(self.look.get(use)) for use in ("font", "western_font")]
            for font in [font for font in fonts if font.is_symbol][:1]:
                SubElement(about, "rFonts", ascii=font.name)
        return self.run

    def move_to(self, parent: Element) -> None:
        """后面的字写在这一段的另一处"""

        self.give_up_half()
        self.paragraph, self.run = parent, None

    def add_note(self, note: Element) -> None:
        """放下注的标记。前面不是自动编号的话, 前一个字就是它的样子, docx 里写在标记后面"""

        run = self.open_run()
        before = run[-1]
        run.append(note)
        if before.text:
            mark = SubElement(run, "t")
            before.text, mark.text = before.text[:-1], before.text[-1]

    def give_up_half(self) -> None:
        """双字节的字没等来另一半, 就当它是西文"""

        if self.half:
            half, self.half = self.half, b""
            self.write(half.decode(WESTERN, "replace"))

    def add_look(self, parent: Element) -> Element:
        """现在的样子写成 rPr"""

        about = SubElement(parent, "rPr")
        for name in ("dstrike", *SWITCHES.values()):
            if self.look.get(name):
                SubElement(about, name)
        if self.look.get("raised"):
            SubElement(about, "vertAlign", val="superscript")
        return about

    @property
    def has_content(self) -> bool:
        """这一段写了东西没有"""

        return len(self.paragraph) > 0 or self.half != b""

    def finish(self, about: Element) -> Element:
        """这一段写完了, about 是段落的设置"""

        mark = self.add_look(about)
        for name, tag in REVISIONS.items():
            if name in self.look:
                SubElement(mark, tag)
        self.give_up_half()
        self.paragraph.insert(0, about)
        finished, self.paragraph, self.run = self.paragraph, Element("p"), None
        return finished
