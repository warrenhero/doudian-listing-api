"""来源优先级合并：sources 按优先级从高到低，下标越小优先级越高。"""
from __future__ import annotations


def _rank(source: str | None, sources: list[str]) -> int:
    # 未知来源视为最低优先级
    return sources.index(source) if source in sources else len(sources)


def _has_value(cell: dict | None) -> bool:
    return cell is not None and cell.get("value") not in (None, "")


def merge_cell(existing: dict | None, incoming: dict, sources: list[str]) -> dict:
    if not _has_value(existing):
        return incoming
    if not existing.get("source"):  # 运营手填、来源留空：按 人工 处理，不被覆盖
        return existing
    if _rank(incoming.get("source"), sources) < _rank(existing.get("source"), sources):
        return incoming
    return existing
