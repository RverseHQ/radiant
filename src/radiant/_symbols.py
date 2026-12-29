def _table(chars: dict[int, str]) -> dict[int, str]:
    table = {start + i: c for start, run in chars.items() for i, c in enumerate(run)}
    return table | {0xF000 + code: c for code, c in table.items()}


SYMBOLS = {
    "Wingdings": _table({
        0x6C: "●❍■□", 0x71: "❑❒◆◆◆❖◆☒", 0x80: "⓪①②③④⑤⑥⑦⑧⑨⑩⓿❶❷❸❹❺❻❼❽❾❿", 0x9E: "·•▪○", 0xA4: "◉◎", 0xA7: "▪□", 0xAA: "✦★✶",
        0xD8: "➢", 0xDF: "←→↑↓↖↗↙↘←→↑↓↖↗↙↘⇦⇨⇧⇩⬄⇳", 0xFB: "✗✓☒☑",
    }),
    "Wingdings 2": _table({0x4F: "✗✓☒☑☒☒", 0x69: "⓪①②③④⑤⑥⑦⑧⑨⑩⓿❶❷❸❹❺❻❼❽❾❿", 0x95: "··●●○○", 0xA0: "▪■■□"}),
    "Wingdings 3": _table({0x70: "▲▼△▽◀▶◁▷◣◢◤◥◀▶▲"}),
    "Symbol": _table({
        0x22: "∀", 0x24: "∃", 0x27: "∍", 0x2D: "−", 0x40: "≅ΑΒΧΔΕΦΓΗΙϑΚΛΜΝΟΠΘΡΣΤΥςΩΞΨΖ", 0x5C: "∴", 0x5E: "⊥",
        0x61: "αβχδεφγηιϕκλμνοπθρστυϖωξψζ", 0x7E: "∼", 0xA2: "′≤⁄∞ƒ♣♦♥♠↔←↑→↓°±″≥×∝∂•÷≠≡≈…", 0xC4: "⊗⊕∅∩∪⊃⊇⊄⊂⊆∈∉∠∇®©™∏√⋅¬∧∨⇔⇐⇑⇒⇓",
        0xE5: "∑", 0xF2: "∫",
    }),
}  # fmt: skip
"""符号字体把图形画在普通字符或私用区字符上, 这里换成看起来一样的字"""
