from pathlib import Path

import pytest

import radiant

SAMPLES = Path(__file__).parent / "samples"
"""每份样本旁边的同名 .md 是人用 Office 打开看到的样子, 读不了的放在它该抛的错误的目录里"""


NAMES = sorted(path.relative_to(SAMPLES).as_posix() for path in SAMPLES.glob("*/*") if path.suffix != ".md")
"""每份样本是一个测试"""


@pytest.mark.parametrize("name", NAMES)
def test_sample(name: str) -> None:
    """读出来的和期望逐字相同, 或抛出目录名说的那种错误"""

    path = SAMPLES / name
    data = path.read_bytes()
    if path.parent.name.endswith("Error"):
        with pytest.raises(getattr(radiant, path.parent.name)):
            radiant.read(data)
    else:
        assert radiant.read(data) == path.with_suffix(".md").read_text(encoding="utf-8", newline="")
