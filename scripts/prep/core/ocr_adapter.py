import json
import re


def extract_json(raw: str) -> dict | None:
    text = re.sub(r"```[a-zA-Z]*", "", raw)
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end < start:
        return None
    try:
        data = json.loads(text[start:end + 1])
    except ValueError:
        return None
    return data if isinstance(data, dict) else None


def keyword_in(name: str, keyword: str) -> bool:
    """ASCII 关键词整词匹配（INTERLINING 不算 LINING）；中文关键词子串匹配。"""
    if keyword.isascii():
        return re.search(rf"(?<![A-Za-z]){re.escape(keyword)}(?![A-Za-z])", name, re.I) is not None
    return keyword in name


def _match_index(name: str, section_map: dict) -> int | None:
    for rule in section_map.get("rules", []):
        if any(keyword_in(name, m) for m in rule["match"]):
            return rule["index"]
    return None


def _parse_percent(value) -> float | None:
    try:
        return float(re.sub(r"[%\s]", "", str(value)))
    except ValueError:
        return None


def adapt_ocr(raw: str | dict, section_map: dict) -> dict:
    data = extract_json(raw) if isinstance(raw, str) else raw
    if data is None:
        raise ValueError("OCR 输出无法解析为 JSON")
    sections = data.get("sections")
    if not isinstance(sections, list):
        raise ValueError("OCR 输出缺少 sections")

    parts, unmapped, warnings = [], [], []
    seen: set[int] = set()
    for sec in sections:
        name = sec.get("section") or ""
        index = _match_index(name, section_map)
        if index is None:
            unmapped.append(name)
            continue
        if index in seen:
            unmapped.append(name)
            warnings.append(f"段「{name}」与已识别段映射到同一部件{index}，未合并，请人工确认")
            continue
        seen.add(index)
        comps = [
            {"name": c.get("chinese") or c.get("english") or "",
             "percent": _parse_percent(c.get("percentage"))}
            for c in sec.get("components") or []
        ]
        parts.append({"index": index, "components": comps})

    origin = data.get("origin") or {}
    origin_text = None if origin.get("status") == "待确认" else (origin.get("raw_text") or None)
    result = {"parts": parts, "unmapped": unmapped, "origin": origin_text}
    if warnings:
        result["warnings"] = warnings
    return result
