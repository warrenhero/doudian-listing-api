"""按类目字典生成字段规则：python -X utf8 scripts/prep/cli/gen_field_rules.py \
    --categories references/draft/categories --out references/prep/field-rules \
    --klass resources/config/attribute-klass.json

文件名用 category_id：同名叶子（童装/女装/男装的「夹克」「卫衣」「半身裙」）必须各自一份，
取值与必填差异只在 cid 里。手工叶子规则（auto-1）只作清单外类目的兜底，不再阻止同叶子生成 cid 规则。
`--force` 覆盖按 cid 生成的规则，不碰手工叶子文件。
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

TYPE_MAP = {"composition": "composition", "search": "select", "text": "text",
            "single": "select", "multi": "select", "measure": "text"}


def build_rules(category: dict, klass_map: dict[str, int]) -> dict:
    fields = []
    for p in category.get("properties") or []:
        item = {"key": p["name"], "label": p["name"], "id": p["id"],
                "type": TYPE_MAP.get(p.get("input"), "text"),
                "required": bool(p.get("required")),
                "allow_custom": bool(p.get("allow_custom")),
                "klass": int(klass_map.get(p["name"], 0))}
        if p.get("input") == "composition":
            item["composition"] = p.get("composition") or []
        if p.get("input") == "multi":
            item["multi"] = True
        if p.get("options"):
            item["options"] = [o["name"] for o in p["options"]]
        fields.append(item)
    return {"category": category["path"][-1], "rules_version": "auto-2", "fields": fields}


def write_rules(categories_dir: Path, out_dir: Path, klass_map: dict,
                force: bool = False) -> dict:
    out_dir.mkdir(parents=True, exist_ok=True)
    created = skipped = 0
    unknown: dict[str, list[str]] = {}
    for f in sorted(Path(categories_dir).glob("*.json")):
        c = json.loads(f.read_text(encoding="utf-8"))
        leaf = c["path"][-1]
        target = out_dir / f"{c['category_id']}.json"
        if target.exists() and not force:
            skipped += 1
            rules = json.loads(target.read_text(encoding="utf-8"))
        else:
            rules = build_rules(c, klass_map)
            target.write_text(json.dumps(rules, ensure_ascii=False, indent=1), encoding="utf-8")
            created += 1
        for field in rules.get("fields") or []:
            if field["klass"] == 0:
                unknown.setdefault(field["key"], []).append(leaf)
    return {"created": created, "skipped": skipped, "unknown": unknown}


def main() -> None:
    p = argparse.ArgumentParser(description="按类目字典生成字段规则")
    p.add_argument("--categories", default="references/draft/categories")
    p.add_argument("--out", default="references/prep/field-rules")
    p.add_argument("--klass", default="resources/config/attribute-klass.json")
    p.add_argument("--force", action="store_true", help="覆盖已有 cid 规则（不碰手工叶子规则）")
    a = p.parse_args()
    klass_map = json.loads(Path(a.klass).read_text(encoding="utf-8")) if Path(a.klass).is_file() else {}
    result = write_rules(Path(a.categories), Path(a.out), klass_map, force=a.force)
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
