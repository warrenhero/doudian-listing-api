"""类目判定：ERP 类目/粗类 -> 候选叶子类目 -> 看图择一。一律需运营确认。"""
from __future__ import annotations

def pick_category(candidates: list[dict], vision: dict | None, threshold: float, source: str = "看图") -> dict:
    """source 仅在无看图、唯一候选时使用（完整路径命中传 "ERP"）。"""
    if vision is None:
        if len(candidates) == 1:
            return {"value": candidates[0]["cid"], "source": source, "confidence": None,
                    "evidence": candidates[0]["path"], "needs_confirm": True}
        return {"value": None, "pending": True, "candidates": candidates, "confidence": None}
    conf = vision.get("confidence")
    if vision.get("cid") in {c["cid"] for c in candidates} and conf is not None and conf >= threshold:
        return {"value": vision["cid"], "source": "看图", "confidence": conf,
                "evidence": vision.get("evidence", ""), "needs_confirm": True}
    return {"value": None, "pending": True, "candidates": candidates, "confidence": conf}
