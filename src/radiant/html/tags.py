import re
from collections.abc import Iterator
from dataclasses import dataclass
from html import unescape
from html.entities import html5

W = r"\t\n\r\f "
"""网页认的空白"""

ATTRIBUTE = rf"""(?<=['"{W}/])([^{W}/>][^{W}/=>]*)(?:[{W}]*=[{W}]*('[^']*'|"[^"]*"|(?!['"])[^>{W}]*))?"""
"""一个属性, 可以没有值, 值可以没有引号"""

ATTRIBUTES = re.compile(ATTRIBUTE)

TOKEN = re.compile(
    rf"<(?:(?P<end>/?)(?P<name>[a-zA-Z][^{W}/>]*)(?>[{W}/]*(?:{ATTRIBUTE}[{W}/]*)*)>"  # 标签
    r"|!--(?:-?>|.*?--!?>)|!\[CDATA\[.*?\]\]>|(?:!(?!--|\[CDATA\[)|\?|/(?![a-zA-Z]))[^>]*>"  # 注释, 声明等看不见的
    r"|(?P<broken>[a-zA-Z!?]|/.))",
    re.DOTALL,
)
"""一个标签或注释, 其余都是字。没有写完的, 从这里到最后都看不见"""

REFERENCE = re.compile(r"&(?:#\d+|#[xX][0-9a-fA-F]+|[a-zA-Z][a-zA-Z0-9]*)[;=]?", re.ASCII)
"""属性里的实体"""

RAW = {"script", "style", "xmp", "iframe", "noembed", "noframes", "textarea", "title", "plaintext"}
"""里面写的都是字, 到它的结尾为止"""

ESCAPED = {"textarea", "title"}
"""其中实体照样是实体的"""


@dataclass(eq=False, slots=True)
class Tag:
    """标签的开头或结尾。写得一模一样的是同一个对象, 所以可以拿来记住和它有关的结果"""

    name: str
    attributes: dict[str, str]
    is_end: bool
    is_closed: bool
    """写成 <br/> 这样"""


def split(source: str) -> Iterator[Tag | str]:
    """把网页切成标签和它们之间的字"""

    known: dict[str, Tag] = {}
    """一份网页几千个标签, 不同的往往只有几百个"""
    at = 0
    tokens = TOKEN.finditer(source)
    while token := next(tokens, None):
        if at < token.start():
            yield unescape(source[at : token.start()])
        if token["broken"]:
            return

        at = token.end()
        if not token["name"]:
            continue
        text = token[0]
        if text not in known:
            known[text] = read_tag(text, token["name"].lower(), bool(token["end"]))
        tag = known[text]
        yield tag

        if tag.name in RAW and not tag.is_end and not tag.is_closed:
            ending = re.compile(rf"</{tag.name}(?=[{W}/>])", re.IGNORECASE | re.ASCII).search(source, at)
            end = ending.start() if ending and tag.name != "plaintext" else len(source)
            if at < end:
                yield unescape(source[at:end]) if tag.name in ESCAPED else source[at:end]
            at = end
            tokens = TOKEN.finditer(source, at)
    if at < len(source):
        yield unescape(source[at:])


def read_tag(text: str, name: str, is_end: bool) -> Tag:
    """一个标签, 属性写了两遍的, 前面的算数"""

    attributes: dict[str, str] = {}
    end = 0
    for attribute in ATTRIBUTES.finditer(text, 1 + is_end + len(name)):
        value = attribute[2] or ""
        value = value[1:-1] if value[:1] in ("'", '"') else value
        attributes.setdefault(attribute[1].lower(), REFERENCE.sub(read_reference, value))
        end = attribute.end()
    # 没有引号的值后面紧跟着的斜线, 是值的一部分
    return Tag(name, attributes, is_end, text.endswith("/>") and end < len(text) - 1)


def read_reference(reference: re.Match[str]) -> str:
    """属性里的实体名字要整个对上, 不然网址里的参数也会被当成实体"""

    name = reference[0][1:]
    return unescape(reference[0]) if name[0] == "#" or name in html5 else reference[0]
