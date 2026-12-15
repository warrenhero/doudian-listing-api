import re
from dataclasses import dataclass, field

_SLOT = re.compile(r"\{(.+?)\}")
_STAR = re.compile(r"^(.+?同款)\s*(.+)$")


def split_name(name: str) -> tuple[str, str]:
    """商品名称 -> (明星同款槽位, 衣服特征槽位)。同款前缀带一个尾随空格，槽位为空时标题里不留空格。"""
    m = _STAR.match(name)
    return (m.group(1) + " ", m.group(2)) if m else ("", name)


@dataclass
class TitleResult:
    text: str
    missing: list[str] = field(default_factory=list)


def render_title(template: str, slots: dict[str, str]) -> TitleResult:
    missing: list[str] = []

    def fill(m: re.Match) -> str:
        name = m.group(1)
        value = slots.get(name)
        if not value:
            if name not in missing:
                missing.append(name)
            return ""
        return value

    return TitleResult(_SLOT.sub(fill, template), missing)
