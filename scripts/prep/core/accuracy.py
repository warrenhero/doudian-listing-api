"""看图准确率：把门禁后的看图结果与人工 truth 逐键比对。"""
from __future__ import annotations


def compare_vision(gated: dict[str, dict], truth: dict[str, str]) -> dict:
    rows = []
    counts = {"correct": 0, "wrong": 0, "pending": 0}
    for key, expected in truth.items():
        cell = gated.get(key)
        if cell is None or cell.get("pending"):
            got, result = None, "pending"
        else:
            got = cell.get("value")
            result = "correct" if got == expected else "wrong"
        counts[result] += 1
        rows.append({"key": key, "truth": expected, "got": got, "result": result})
    return {"total": len(truth), **counts, "rows": rows}
