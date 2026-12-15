"""看图结果入 Base：python scripts/cli/apply_vision.py --base-token T --product <rid> [--category-vision <c.json>] [--vision <v.json>]

--category-vision：宿主按 references/category-vision-prompt.md 看主图的回复 {"cid","confidence","evidence"}。
  ERP 已唯一确定类目时跳过看图；类目一律标 待确认，等运营确认。
--vision：宿主按 references/vision-prompt.md 看图的回复 {"items":[{"key","value","confidence","evidence"}]}。
  只放行该类目字段规则里 klass==3 的字段；低置信度/选项外/有 unmatched → 待确认、不写值。回复格式不对 → vision_error，什么都不写。
两者可同时给，先定类目再看图。类目未定时 --vision 报 vision_error。
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from cli._common import (CATEGORY_KEY, SOURCES, VISION_LOG, as_text,  # noqa: E402
                         backfill_required, category_candidates, category_locked, category_path, category_row,
                         erp_category_text, rules_file_for, load_config, make_store,
                         read_json_file, rules_for, run)
from core.category import pick_category  # noqa: E402
from core.fields import build_field_rows  # noqa: E402
from core.vision_gate import gate_vision, in_options  # noqa: E402

THRESHOLD = load_config("rules-seed.json")["vision_threshold"]
ALWAYS_CONFIRM = load_config("rules-seed.json").get("always_confirm", [])


def apply_category(store, rid: str, path: str | None) -> dict:
    if category_locked(store, rid):  # 运营已确认/人工：重跑不得改动
        row = store.read_field_rows(rid).get(CATEGORY_KEY) or {}
        return {"value": row.get("值"), "skipped": "类目已确认或人工，未改动"}
    cands = category_candidates(erp_category_text(store, rid))
    if len(cands) == 1:  # ERP 已唯一确定，不用看图（低置信度看图会把它变成待确认空值）
        pick = pick_category(cands, None, THRESHOLD, source="ERP")
    else:
        vision = read_json_file(path)
        try:
            if not isinstance(vision, dict):
                raise TypeError("回复不是 JSON 对象")
            pick = pick_category(cands, vision, THRESHOLD)
        except (AttributeError, TypeError) as exc:
            return {"value": None, "candidates": cands, "error": f"类目看图回复格式不对: {exc}"}
    written = store.write_field_rows(rid, [category_row(pick)], SOURCES)
    row = store.read_field_rows(rid).get(CATEGORY_KEY) or {}
    out = {"value": row.get("值"), "candidates": cands}
    if written["created"] or written["updated"]:
        if row.get("值"):
            store.set_product_flag(rid, "类目", category_path(row["值"]))
    return out


def apply_vision(store, rid: str, path: str) -> dict:
    name, rules = rules_for(store, rid)
    if rules is None:
        return {"vision_error": f"类目未定或缺字段规则文件（类目: {name or '待确认'}），先确定类目"}
    vision = read_json_file(path)
    try:
        if not isinstance(vision, dict):
            raise TypeError("回复不是 JSON 对象")
        cells = gate_vision(vision, rules["fields"], THRESHOLD, ALWAYS_CONFIRM)
    except (AttributeError, TypeError, ValueError) as exc:
        return {"vision_error": f"看图回复格式不对，按看图失败处理: {exc}"}
    # 设计 §5：非必填字段没有把握就不填、不算缺项；必填字段保留 待确认
    required = {f["key"] for f in rules["fields"] if f.get("required")}
    # 低置信但给出了合法候选：一律进待确认（运营一眼可见，也防默认值悄悄盖掉）；没有候选的非必填字段仍不填、不算缺项
    by_key = {f["key"]: f for f in rules["fields"]}
    cells = {k: c for k, c in cells.items()
             if not c.get("pending") or k in required or c.get("unmatched")
             or (c.get("candidate") not in (None, "") and in_options(by_key[k], c["candidate"]))}
    for k, c in cells.items():
        if c.get("unmatched"):
            seen = "、".join(map(str, c["unmatched"])) if isinstance(c["unmatched"], list) else str(c["unmatched"])
            c["evidence"] = (f"图中可见但下拉无对应项：{seen}；可对应的候选：{c.get('candidate') or '无'}。"
                             f"{c.get('evidence', '')}")
        elif c.get("confirm_required"):
            c["evidence"] = (f"看图候选「{c['candidate']}」（置信度{c.get('confidence')}），该字段须人工确认："
                             f"{c.get('evidence', '')}")
        elif c.get("pending") and c.get("candidate") not in (None, ""):
            c["evidence"] = f"看图候选「{c['candidate']}」置信度{c.get('confidence')}低于阈值{THRESHOLD}：{c.get('evidence', '')}"
    specs = [f for f in rules["fields"] if f["key"] in cells]
    rows = [dict(r, 值=as_text(r["值"])) for r in build_field_rows(specs, cells)]
    if rows:
        store.write_field_rows(rid, rows, SOURCES)
    store.add_log({"title": VISION_LOG, "type": "看图", "product_rid": rid, "keys": sorted(cells)})
    return {"written": [k for k, c in cells.items() if not c.get("pending")],
            "pending": [k for k, c in cells.items() if c.get("pending")]}


def apply(args, exec) -> dict:
    if not (args.vision or args.category_vision):
        raise ValueError("至少给 --vision 或 --category-vision 之一")
    store = make_store(args.base_token, exec)
    out = {"written": [], "pending": [], "vision_error": None}
    if args.category_vision:
        out["category"] = apply_category(store, args.product, args.category_vision)
    out.setdefault("category", {})["rules_file"] = rules_file_for(store, args.product)
    backfill_required(store, args.product)  # 类目刚定：补必填缺失行
    if args.vision:
        out.update(apply_vision(store, args.product, args.vision))
    return out


def main(argv: list[str] | None = None, exec=None) -> int:
    p = argparse.ArgumentParser(description="看图结果入 Base")
    p.add_argument("--base-token", help="可省：默认用 bootstrap 记下的 Base")
    p.add_argument("--product", required=True, help="商品 record_id")
    p.add_argument("--vision", help="③ 类字段看图回复文件")
    p.add_argument("--category-vision", help="类目看图回复文件")
    args = p.parse_args(argv)
    return run(lambda: apply(args, exec))


if __name__ == "__main__":
    sys.exit(main())
