"""批次状态与断点续跑：python scripts/cli/batch_status.py --base-token T --batch-no <款式编码> [--mark-collected]

输出 {"next_step", "gaps":[{"product","key","status"}], "products":[...]}。
每次运行都会（类目已定且有规则文件时）为必填却没有字段行的字段补"缺失"行（幂等，不碰已有行）。
--mark-collected：仅当 next_step 为 mark_collected 时勾选"收集完成"（触发 Base 自动化的缺项/待确认通知），然后重新计算状态。"已确认"永不由本脚本勾选。
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from cli._common import (CATEGORY_KEY, backfill_required, category_path, find_batch, make_store,  # noqa: E402
                         rules_file_for, run, vision_done)
from core.fields import count_gaps, count_missing, count_pending  # noqa: E402
from core.flow import next_step  # noqa: E402


def sync_counts(store, product: dict, rows: dict) -> None:
    """把缺项数/待确认数写进商品表（幂等），供"资料状态"公式与运营直接看。"""
    counts = {"缺项数": count_missing(list(rows.values())),
              "待确认数": count_pending(list(rows.values()))}
    for name, value in counts.items():
        if product.get(name) != value:
            store.set_product_flag(product["record_id"], name, value)


def sync_category(store, product: dict, rows: dict) -> None:
    """商品资料.类目 跟随已定的类目行（已填/人工，或 ERP 唯一候选）；与现值相同则不写，幂等。"""
    row = rows.get(CATEGORY_KEY) or {}
    if not row.get("值") or not (row["状态"] == "已填" or row["来源"] in ("人工", "ERP")):
        return
    path = category_path(row["值"])
    if path and path != product.get("类目"):
        store.set_product_flag(product["record_id"], "类目", path)


def snapshot(store, batch_no: str) -> tuple[list[dict], list[dict]]:
    batch = find_batch(store, batch_no)
    products = store.list_products(batch) if batch else []
    states, gaps = [], []
    for p in products:
        backfill_required(store, p["record_id"])  # 类目后定也要补必填缺失行（幂等）
        rows = store.read_field_rows(p["record_id"])
        sync_category(store, p, rows)
        sync_counts(store, p, rows)
        gaps += [{"product": p.get("款式键"), "key": k, "status": r["状态"]}
                 for k, r in rows.items() if r["状态"] != "已填"]
        states.append({"record_id": p["record_id"], "style_code": p.get("款式键"),
                       "vision_required": rules_file_for(store, p["record_id"]) is not None,
                       "vision_done": vision_done(store, p["record_id"]),
                       "collected": bool(p.get("收集完成")), "gaps": count_gaps(list(rows.values())),
                       "confirmed": bool(p.get("已确认"))})
    return states, gaps


def mark_collected(store, states: list[dict]) -> None:
    for s in states:
        if s["collected"] or (s["vision_required"] and not s["vision_done"]):
            continue
        store.set_product_flag(s["record_id"], "收集完成", True)


def status(args, exec) -> dict:
    store = make_store(args.base_token, exec, style_code=args.batch_no)
    states, gaps = snapshot(store, args.batch_no)
    if args.mark_collected and next_step(states) == "mark_collected":
        mark_collected(store, states)
        states, gaps = snapshot(store, args.batch_no)
    return {"next_step": next_step(states), "gaps": gaps, "products": states}


def main(argv: list[str] | None = None, exec=None) -> int:
    p = argparse.ArgumentParser(description="批次状态 / 下一步")
    p.add_argument("--base-token", help="可省：默认用 bootstrap 记下的 Base")
    p.add_argument("--batch-no", required=True, help="批次号 = 款式编码")
    p.add_argument("--mark-collected", action="store_true")
    args = p.parse_args(argv)
    return run(lambda: status(args, exec))


if __name__ == "__main__":
    sys.exit(main())
