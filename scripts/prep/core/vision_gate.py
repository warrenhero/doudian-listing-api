"""看图结果门禁：仅放行 klass==3 字段；低置信度、选项非法、看到了没有对应选项的部件，一律待确认。"""
from __future__ import annotations


def in_options(spec: dict, value) -> bool:
    if spec.get("type") != "select":
        return True
    options = spec.get("vision_options") or spec.get("options") or []
    values = value if isinstance(value, list) else [value]
    if isinstance(value, list) and not spec.get("multi"):
        return False
    return bool(values) and all(v in options for v in values)


def gate_vision(vision: dict, specs: list[dict], threshold: float,
                always_confirm: list[str] | tuple = ()) -> dict[str, dict]:
    by_key = {s["key"]: s for s in specs if s.get("klass") == 3}
    result: dict[str, dict] = {}
    for it in (vision or {}).get("items") or []:
        spec = by_key.get(it.get("key"))
        if spec is None:
            continue
        value, conf, evidence = it.get("value"), it.get("confidence"), it.get("evidence", "")
        unmatched = it.get("unmatched")
        if unmatched:
            result[spec["key"]] = {"value": None, "source": None, "confidence": conf, "evidence": evidence,
                                   "pending": True, "candidate": value, "unmatched": unmatched}
        elif conf is not None and conf >= threshold and value not in (None, "") and in_options(spec, value):
            if spec["key"] in always_confirm:  # 看得再准也要运营点头：只给候选，不写值
                result[spec["key"]] = {"value": None, "source": None, "confidence": conf, "evidence": evidence,
                                       "pending": True, "candidate": value, "confirm_required": True}
            else:
                result[spec["key"]] = {"value": value, "source": "看图", "confidence": conf, "evidence": evidence}
        else:
            result[spec["key"]] = {"value": None, "source": None, "confidence": conf,
                                   "evidence": evidence, "pending": True, "candidate": value}
    return result
