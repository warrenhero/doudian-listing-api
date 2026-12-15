"""弹力按主面料成分判定。客户口径：一般只填 无弹力 / 微弹力，不确定留空待人工（需求文档 REQ-01 ④ 类）。

- 主面料没有任何弹性纤维 → 无弹力
- 只含低弹丝，或氨纶类合计 < 5% → 微弹力
- 氨纶类合计 ≥ 5%、成分缺失、含无约定写法的弹性纤维（如高弹丝）→ None，交运营确认
"""
from __future__ import annotations

import re

_PART = re.compile(r"(\d+(?:\.\d+)?)\s*[%％]\s*([^\d%％\s,，、;；+]+)")
SPANDEX = ("氨纶", "聚氨酯弹性纤维", "莱卡", "聚烯烃弹性纤维", "橡胶丝")
LOW_ELASTIC_YARN = "低弹丝"
SLIGHT_LIMIT = 5.0


def stretch_from_fabric(text: str | None) -> tuple[str | None, str]:
    """text 是 面料材质 行的值，形如 "44.6%棉 55.4%低弹丝"。返回 (弹力选项或 None, 判定依据)。"""
    parts = [(name, float(pct)) for pct, name in _PART.findall(text or "")]
    if not parts or abs(sum(p for _, p in parts) - 100) > 0.01:
        return None, f"面料成分缺失或合计不为 100，无法判定弹力: {text or '空'}"
    spandex = round(sum(p for n, p in parts if any(s in n for s in SPANDEX)), 2)
    basis = f"主面料 {text}；氨纶类合计 {spandex:g}%"
    unknown = [n for n, _ in parts
               if "弹" in n and LOW_ELASTIC_YARN not in n and not any(s in n for s in SPANDEX)]
    if unknown:
        return None, f"{basis}；{'、'.join(unknown)} 没有约定的判定写法"
    if spandex >= SLIGHT_LIMIT:
        return None, f"{basis}，达到 {SLIGHT_LIMIT:g}% 以上，只填无弹力/微弹力的口径不覆盖"
    if spandex > 0:
        return "微弹力", basis
    if any(LOW_ELASTIC_YARN in n for n, _ in parts):
        return "微弹力", f"{basis}；含低弹丝"
    return "无弹力", basis
