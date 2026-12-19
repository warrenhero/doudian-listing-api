"""② 类默认值：意图 → 到类目选项里找对应项；标了 direct 的字段无对应项也直接填值（抖店填写时再新建/手动输入）。"""
from __future__ import annotations

import json
from pathlib import Path

INTENTS_PATH = Path(__file__).resolve().parents[3] / "resources" / "config" / "intents.json"


def load_intents(path: Path = INTENTS_PATH) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def intents_for(intents: dict, path: str | None) -> dict:
    """按完整类目路径取默认值意图；重名叶子（女装/男装/童装）互不串用。"""
    if not path:
        return {}
    key = " > ".join(part.strip() for part in str(path).split(">") if part.strip())
    return intents.get(key) or {}


def resolve_intent(spec: dict, rule: dict | None) -> dict:
    candidates = (rule or {}).get("candidates") or []
    options = spec.get("options") or []
    for cand in candidates:
        if cand in options:
            return {"value": cand, "source": "默认值"}
    if candidates and (rule or {}).get("direct"):
        return {"value": candidates[0], "source": "默认值", "needs_create": True}
    return {"value": None, "pending": True, "candidate": candidates[0] if candidates else None}
