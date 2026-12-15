"""款字段行构建与缺口统计。type 等字段规则属性不参与判断，仅 required 生效。"""
from __future__ import annotations


def build_field_rows(specs: list[dict], cells: dict[str, dict]) -> list[dict]:
    rows = []
    for spec in specs:
        cell = cells.get(spec["key"]) or {}
        required = bool(spec.get("required"))
        value = cell.get("value")
        if cell.get("pending"):
            status, value = "待确认", None
        elif value not in (None, ""):
            status = "已填"
        elif required:
            status, value = "缺失", None
        else:
            status, value = "已填", None
        rows.append({
            "字段键": spec["key"],
            "字段名": spec.get("label", spec["key"]),
            "值": value,
            "来源": cell.get("source"),
            "置信度": cell.get("confidence"),
            "必填": required,
            "状态": status,
            "证据": cell.get("evidence", ""),
        })
    return rows


def count_gaps(rows: list[dict]) -> int:
    return sum(1 for r in rows if r["状态"] != "已填")


def count_missing(rows: list[dict]) -> int:
    """缺项数：必填但没有值的行。"""
    return sum(1 for r in rows if r["状态"] == "缺失")


def count_pending(rows: list[dict]) -> int:
    """待确认数：算出来了但还没经运营确认的行。"""
    return sum(1 for r in rows if r["状态"] == "待确认")
