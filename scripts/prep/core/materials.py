ROLES = {1: "主面料", 2: "里料"}
TOLERANCE = 1e-6


def validate_parts(ocr: dict) -> dict:
    errors: list[str] = []
    parts: list[dict] = []
    raw_parts = ocr.get("parts") or []
    if not raw_parts:
        errors.append("未识别到任何部件成分")
    for raw in raw_parts:
        index = raw["index"]
        role = ROLES.get(index, "其他部件")
        comps = []
        total = 0.0
        valid = True
        for c in raw.get("components") or []:
            pct = c.get("percent")
            if pct is None:
                errors.append(f"{role}(部件{index})成分「{c.get('name')}」比例无法解析")
                valid = False
                continue
            comps.append({"name": c["name"], "percent": float(pct)})
            total += float(pct)
        if valid and abs(total - 100) > TOLERANCE:
            errors.append(f"{role}(部件{index})成分比例之和为 {total:g}，应为 100")
        parts.append({"index": index, "role": role, "components": comps})
    return {"ok": not errors, "parts": parts, "errors": errors}
