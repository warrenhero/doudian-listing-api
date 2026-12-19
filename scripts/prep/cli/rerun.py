"""重跑状态：python scripts/prep/cli/rerun.py --folder F --mode full|b|check [--style-code C]

- check：只读，返回该款状态（含草稿ID），供入口判断是否要问“重跑”。
- full：清 收集完成/已确认，草稿状态置「未开始」，保留草稿ID；随后重跑 A+B。
- b：只把草稿状态置「未开始」，保留 A 段数据；随后只重跑 B。

只动状态，不删字段行、不删流水、不删 Base。
"""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from cli._common import (CliError, make_store, read_binding, run,  # noqa: E402
                         write_binding)


def _one(v):
    return v[0] if isinstance(v, list) and v else v


def _pick(store, code: str | None, folder: str | None) -> dict:
    rows = store._rows("products")
    key = code or (Path(folder).name if folder else None)
    match = [r for r in rows if key and str(r.get("款式键") or "") == key]
    if len(match) != 1:
        raise CliError(f"找不到唯一的商品记录（款式编码={key or '未给'}，候选 {len(match)} 条）")
    return match[0]


def _store(args, exec):
    """写入模式：只用该款的独立 Base；没有就报错让调用方先 bootstrap。"""
    return make_store(args.base_token, exec, folder=args.folder, style_code=args.style_code), "product"


def _check_store(args, exec):
    """只读检查：独立 Base 优先，没有再看旧 base_token。"""
    try:
        return _store(args, exec)
    except CliError:
        legacy = args.base_token or read_binding().get("base_token")
        if not legacy:
            raise
        return make_store(legacy, exec), "legacy"


def check(args, exec) -> dict:
    """只读查状态；该款还没有 Base 或商品记录时返回 found=false，交给正常流程。"""
    if not args.base_token:
        read_binding()  # 绑定文件损坏时直接报 CliError，不当作“该款未建 Base”吞掉
    try:
        store, source = _check_store(args, exec)
        product = _pick(store, args.style_code, args.folder)
    except CliError:
        return {"found": False, "source": None, "product_rid": None,
                "style_code": args.style_code, "资料状态": None, "草稿状态": None,
                "草稿ID": None, "uploaded": False}
    draft_id = _one(product.get("草稿ID")) or None
    draft_state = _one(product.get("草稿状态"))
    return {"found": True, "source": source, "product_rid": product["record_id"],
            "style_code": str(product.get("款式键") or args.style_code or ""),
            "资料状态": _one(product.get("资料状态")), "草稿状态": draft_state,
            "草稿ID": draft_id, "uploaded": bool(draft_id or draft_state == "草稿已保存")}


def rerun(args, exec) -> dict:
    if args.mode == "check":
        return check(args, exec)
    if args.mode not in ("full", "b"):
        raise CliError(f"未知模式：{args.mode}")
    store, source = _store(args, exec)
    product = _pick(store, args.style_code, args.folder)
    rid = product["record_id"]
    draft_id = _one(product.get("草稿ID")) or None
    store.set_product_flag(rid, "草稿状态", "未开始")
    if args.mode == "full":
        for name in ("收集完成", "已确认"):
            store.set_product_flag(rid, name, False)

    code = str(product.get("款式键") or args.style_code or "")
    binding = read_binding()
    last = dict(binding.get("last_batch") or {})
    last.update({"style_code": code, "base_token": store.base})
    if args.folder:
        last["folder"] = os.path.abspath(args.folder)
    write_binding(active={"folder": Path(args.folder).name if args.folder else code, "style_code": code},
                  last_batch=last)
    return {"mode": args.mode, "source": source, "product_rid": rid, "style_code": code,
            "draft_id": draft_id, "had_draft": bool(draft_id),
            "next_step": "run_vision" if args.mode == "full" else "b_draft"}


def main(argv: list[str] | None = None, exec=None) -> int:
    p = argparse.ArgumentParser(description="重跑复位 / 只读状态")
    p.add_argument("--base-token", help="可省：默认该款的 Base")
    p.add_argument("--folder", help="款目录")
    p.add_argument("--style-code", help="款式编码")
    p.add_argument("--mode", choices=["full", "b", "check"], default="check")
    args = p.parse_args(argv)
    return run(lambda: rerun(args, exec))


if __name__ == "__main__":
    sys.exit(main())
