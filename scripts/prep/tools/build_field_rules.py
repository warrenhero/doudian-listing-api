"""categories/<cid>.json → references/field-rules/<类目键>.json，按 klass-map.json 补 klass。

用法：python tools/build_field_rules.py <cid> <类目键> [--out DIR] [--src DIR]
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

SKILL = Path(__file__).resolve().parents[3]
KLASS_MAP_PATH = SKILL / "resources" / "config" / "klass-map.json"
VISION_OPTIONS_PATH = SKILL / "resources" / "config" / "vision-options.json"
DEFAULT_OUT = SKILL / "references" / "field-rules"
DEFAULT_SRC = SKILL.parents[2] / "docs" / "抖店字段" / "template" / "categories"

_TYPE = {"single": "select", "multi": "select", "search": "select", "text": "text",
         "composition": "composition", "measure": "text"}


def build_rules(category_json: dict, klass_map: dict, category_key: str,
                vision_options: dict | None = None) -> dict:
    fields = []
    for p in category_json["properties"]:
        field = {"key": p["name"], "label": p["name"], "id": p["id"],
                 "type": _TYPE[p["input"]], "required": bool(p.get("required")),
                 "allow_custom": bool(p.get("allow_custom")),
                 "klass": klass_map.get(p["name"], 0)}
        if p["input"] == "composition":
            field["composition"] = p["composition"]
        elif field["type"] == "select":
            field["options"] = list(dict.fromkeys(o["name"] for o in p.get("options") or []))
            if p["input"] == "multi":
                field["multi"] = True
            subset = (vision_options or {}).get(p["name"])
            if subset:  # 选项太多的字段：看图只给这个子集
                field["vision_options"] = [o for o in subset if o in field["options"]]
        fields.append(field)
    return {"category": category_key, "rules_version": "auto-1", "fields": fields}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("cid")
    ap.add_argument("category_key")
    ap.add_argument("--out", type=Path, default=DEFAULT_OUT)
    ap.add_argument("--src", type=Path, default=DEFAULT_SRC)
    a = ap.parse_args()
    data = json.loads((a.src / f"{a.cid}.json").read_text(encoding="utf-8"))
    klass_map = json.loads(KLASS_MAP_PATH.read_text(encoding="utf-8"))
    vision_options = json.loads(VISION_OPTIONS_PATH.read_text(encoding="utf-8"))
    rules = build_rules(data, klass_map, a.category_key, vision_options)
    a.out.mkdir(parents=True, exist_ok=True)
    target = a.out / f"{a.category_key}.json"
    target.write_text(json.dumps(rules, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"{target} ({len(rules['fields'])} fields)")


if __name__ == "__main__":
    main()
