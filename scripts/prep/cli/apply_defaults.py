"""② 类默认值入 Base：python scripts/cli/apply_defaults.py --base-token T --product <rid>

须在类目确定后运行（意图按类目选项解析）。来源=默认值，优先级最低：
已有值的字段一律跳过（不覆盖人工/ERP/OCR/看图）；意图在该类目选项里找不到 → 仅当该字段还没有行时写 待确认 行。
另写 rules-seed.json 的类目无关默认值（草稿价、初始库存、身高、体重区间、发货时间）；
上市时间填运行当年。
"""
from __future__ import annotations

import argparse
import datetime
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from cli._common import SOURCES, CliError, category_path_for, load_config, make_store, rules_for, run  # noqa: E402
from core.fields import build_field_rows  # noqa: E402
from core.intents import intents_for, load_intents, resolve_intent  # noqa: E402


ALWAYS_CONFIRM = load_config("rules-seed.json").get("always_confirm", [])


def seed_value(v) -> str:
    return json.dumps(v, ensure_ascii=False) if isinstance(v, (dict, list)) else str(v)


def current_year() -> int:
    return datetime.date.today().year


def derived_cells() -> dict[str, dict]:
    """不靠类目意图、由运行时推出的值。"""
    return {"上市时间": {"value": str(current_year()), "source": "默认值", "evidence": "运行当年"}}


def apply(args, exec) -> dict:
    store = make_store(args.base_token, exec)
    name, rules = rules_for(store, args.product)
    if rules is None:
        raise CliError(f"类目未定或缺字段规则文件（类目: {name or '待确认'}），先确定类目再套默认值")
    intents = intents_for(load_intents(), category_path_for(store, args.product))
    have = store.read_field_rows(args.product)
    filled = {k for k, r in have.items() if r.get("值") not in (None, "")}

    specs, cells, skipped = [], {}, []
    for spec in rules["fields"]:
        if spec["key"] not in intents:
            continue
        if spec["key"] in filled:
            skipped.append(spec["key"])
            continue
        if "待确认" in (have.get(spec["key"], {}).get("状态") or []):
            skipped.append(spec["key"])  # 看图已留待确认候选，默认值不得盖掉
            continue
        cell = resolve_intent(spec, intents[spec["key"]])
        if spec["key"] in ALWAYS_CONFIRM and not cell.get("pending"):  # 默认值只当候选，须运营确认
            cell = {"value": None, "pending": True, "candidate": cell["value"],
                    "evidence": f"默认候选「{cell['value']}」，该字段须人工确认"}
            specs.append(spec)
            cells[spec["key"]] = cell
            continue
        existing = have.get(spec["key"]) or {}
        if cell.get("pending") and existing.get("值") not in (None, ""):
            skipped.append(spec["key"])  # 空值不覆盖已有人工/看图值
            continue
        if cell.get("pending"):
            cell["evidence"] = (f"意图「{intents[spec['key']].get('intent')}」在本类目选项里无对应项，"
                                f"需在平台正常入口新建后回读")
        elif cell.get("needs_create"):
            cell["evidence"] = (f"默认值（意图「{intents[spec['key']].get('intent')}」）；本类目无对应选项，"
                                f"抖店填写时无选项则手动输入/新建")
        else:
            cell["evidence"] = f"默认值（意图「{intents[spec['key']].get('intent')}」）"
        specs.append(spec)
        cells[spec["key"]] = cell
    derived = derived_cells()
    for spec in rules["fields"]:
        key = spec["key"]
        if key not in derived:
            continue
        if key in filled:
            skipped.append(key)
            continue
        specs.append(spec)
        cells[key] = derived[key]
    # 人工必填字段（如包邮）给了 default 就写默认值，运营可在确认视图里改
    for spec in load_config("rules-seed.json").get("manual_required_fields", []):
        key = spec["key"]
        if spec.get("default") is None or key in filled:
            if key in filled:
                skipped.append(key)
            continue
        if "待确认" in (have.get(key, {}).get("状态") or []):
            skipped.append(key)
            continue
        specs.append(spec)
        cells[key] = {"value": spec["default"], "source": "默认值",
                      "evidence": f"人工必填字段默认值「{spec['default']}」，可在确认视图里改"}
    rows = build_field_rows(specs, cells)

    sold_sizes = {str(r.get("尺码")).strip().upper() for r in store.read_skus(args.product) if r.get("尺码")}
    for key, value in load_config("rules-seed.json")["defaults"].items():
        if key in filled:
            skipped.append(key)
            continue
        if key == "体重区间" and sold_sizes and isinstance(value, dict):  # 尺码以 ERP 实际 SKU 为准，不保留未售尺码
            value = {k: v for k, v in value.items() if str(k).upper() in sold_sizes}
            if not value:
                skipped.append(key)
                continue
        rows.append({"字段键": key, "字段名": key, "值": seed_value(value), "来源": "默认值", "置信度": None,
                     "必填": False, "状态": "已填", "证据": "rules-seed.json 默认值"})
    if rows:
        store.write_field_rows(args.product, rows, SOURCES)
    return {"category": name,
            "written": [r["字段键"] for r in rows if r["值"] not in (None, "")],
            "pending": [r["字段键"] for r in rows if r["值"] in (None, "")],
            "skipped": skipped}


def main(argv: list[str] | None = None, exec=None) -> int:
    p = argparse.ArgumentParser(description="套 ② 类默认值")
    p.add_argument("--base-token", help="可省：默认用 bootstrap 记下的 Base")
    p.add_argument("--product", required=True, help="商品 record_id")
    args = p.parse_args(argv)
    return run(lambda: apply(args, exec))


if __name__ == "__main__":
    sys.exit(main())
