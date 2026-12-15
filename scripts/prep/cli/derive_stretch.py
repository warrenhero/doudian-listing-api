"""弹力按主面料成分推算：python scripts/cli/derive_stretch.py --base-token T --product <rid>

不是默认值：依据 面料材质 行（水洗标 OCR 或 ERP）的成分，来源沿用该行的来源，证据写推算依据。
判定口径见 core/stretch.py（只填 无弹力/微弹力，不确定 → 待确认）。已有值的行不覆盖；
面料材质是人工填写时不替人工判断，弹力进待确认。须在材质写入 Base 之后运行。
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from cli._common import SOURCES, CliError, make_store, rules_for, run  # noqa: E402
from core.fields import build_field_rows  # noqa: E402
from core.stretch import stretch_from_fabric  # noqa: E402

KEY = "弹力"
DERIVABLE_SOURCES = ("水洗标OCR", "ERP")


def apply(args, exec) -> dict:
    store = make_store(args.base_token, exec)
    name, rules = rules_for(store, args.product)
    if rules is None:
        raise CliError(f"类目未定或缺字段规则文件（类目: {name or '待确认'}），先确定类目")
    spec = next((f for f in rules["fields"] if f["key"] == KEY), None)
    if spec is None:
        return {"category": name, "written": [], "pending": [], "skipped": [f"{name} 没有「{KEY}」字段"]}
    have = store.read_field_rows(args.product)
    if (have.get(KEY) or {}).get("值") not in (None, ""):
        return {"category": name, "written": [], "pending": [], "skipped": [KEY]}
    fabric = have.get("面料材质") or {}
    level, basis = stretch_from_fabric(fabric.get("值"))
    source = fabric.get("来源")
    if level and source in DERIVABLE_SOURCES:
        cell = {"value": level, "source": source, "evidence": f"按面料成分推算：{basis}"}
    else:
        why = basis if not level else f"面料材质来源为{source or '人工'}，弹力请人工核对（按成分推算为「{level}」）"
        cell = {"value": None, "pending": True, "evidence": why}
    store.write_field_rows(args.product, build_field_rows([spec], {KEY: cell}), SOURCES)
    done = [KEY] if not cell.get("pending") else []
    return {"category": name, "written": done, "pending": [] if done else [KEY], "skipped": []}


def main(argv: list[str] | None = None, exec=None) -> int:
    p = argparse.ArgumentParser(description="弹力按面料成分推算")
    p.add_argument("--base-token", help="可省：默认用 bootstrap 记下的 Base")
    p.add_argument("--product", required=True, help="商品 record_id")
    args = p.parse_args(argv)
    return run(lambda: apply(args, exec))


if __name__ == "__main__":
    sys.exit(main())
