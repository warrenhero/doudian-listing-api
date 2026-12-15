"""A 段颜色归一化：ERP 颜色名按确定性别名映射到类目标准色。

    python -X utf8 scripts/prep/cli/normalize_colors.py --product <rid> [--category <cid>] [--dry-run]

只做一一对应（米白→米白色）；不做模糊匹配，单色未命中不新建自定义颜色。双色拼接
（黑色/杏色、海军蓝／象牙白）逐段映射后拼成「A/B」：命中类目选项直接用，未命中但类目
允许新增规格值时作为自定义色（source=custom）放行，不允许新增（disable_add）才留在
pending。未命中的颜色留在 pending，由运营在 Base 确认视图改值。写回只改「SKU图片明细」
的颜色列，原值与结果由调用方写入流水。
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from cli._common import CliError, make_store, run  # noqa: E402

SKILL_ROOT = Path(__file__).resolve().parents[3]
CATEGORY_DIR = SKILL_ROOT / "references" / "draft" / "categories"
ALIAS_FILE = SKILL_ROOT / "resources" / "config" / "color-alias.json"
COMBO_SEP = re.compile(r"\s*[/／]\s*")
COMBO_MAX_LEN = 64  # 平台规格值长度上限 spec_value_len_limit


def _one(value) -> str:
    if isinstance(value, list):
        value = value[0] if value else ""
    if isinstance(value, dict):
        value = value.get("text") or value.get("name") or ""
    return "" if value is None else str(value).strip()


def resolve_color(color: str, options: set[str], alias: dict[str, str],
                  allow_custom: bool = False, disable_add: bool = False) -> dict:
    parts = COMBO_SEP.split(color)
    if len(parts) > 1 and all(parts):
        mapped = [part if part in options else alias.get(part, part) for part in parts]
        combo = "/".join(mapped)
        if combo in options:
            return {"value": combo, "source": "combo", "reason": ""}
        if len(combo) > COMBO_MAX_LEN:
            return {"value": None, "source": "combo", "reason": f"拼接色名超过 {COMBO_MAX_LEN} 字符"}
        if allow_custom and not disable_add:
            return {"value": combo, "source": "custom", "reason": ""}
        if disable_add:
            return {"value": None, "source": "custom", "reason": "类目不允许新增规格值，双色拼接需人工处理"}
        return {"value": None, "source": "custom", "reason": "双色拼接不在类目选项且类目不可自定义"}
    if color in options:
        return {"value": color, "source": "exact", "reason": ""}
    target = alias.get(color)
    if target is None:
        return {"value": None, "source": None, "reason": "无别名，不模糊匹配"}
    if target not in options:
        return {"value": None, "source": "alias", "reason": f"别名目标「{target}」不在类目选项"}
    return {"value": target, "source": "alias", "reason": ""}


def plan_color_changes(rows: list[dict], options: set[str], alias: dict,
                       allow_custom: bool = False, disable_add: bool = False) -> dict:
    changes, pending, custom = [], [], []
    for row in rows:
        code = _one(row.get("商品编码"))
        color = _one(row.get("颜色"))
        if not code:
            pending.append({"code": "", "color": color, "reason": "缺商品编码"})
            continue
        if not color:
            pending.append({"code": code, "color": "", "reason": "缺颜色"})
            continue
        result = resolve_color(color, options, alias, allow_custom, disable_add)
        if result["value"] is None:
            pending.append({"code": code, "color": color, "reason": result["reason"]})
        elif result["value"] != color:
            changes.append({"code": code, "from": color, "to": result["value"]})
        if result["source"] == "custom" and result["value"] is not None:
            custom.append({"code": code, "color": result["value"]})
    return {"changes": changes, "pending": pending, "conflicts": [], "custom": custom}


def apply_color_changes(store, product_rid: str, plan: dict) -> dict:
    changed, failed = 0, []
    for item in plan["changes"]:
        if store.update_sku_color(product_rid, item["code"], item["to"]):
            changed += 1
        else:
            failed.append(item["code"])
    return {"changed": changed, "failed": failed}


def color_capability(category: dict) -> dict:
    dim = next((d for d in (category.get("spec") or {}).get("dimensions") or []
                if "颜色" in d.get("name", "")), None)
    if not dim:
        raise ValueError(f"类目 {category.get('category_id', '')} 没有颜色维度")
    limits = (category.get("spec") or {}).get("limits") or {}
    return {"options": {v["name"] for v in dim.get("values") or []},
            "allow_custom": bool(dim.get("allow_custom")),
            "disable_add": bool(limits.get("disable_add"))}


def category_color_options(category_id: str) -> set[str]:
    path = CATEGORY_DIR / f"{category_id}.json"
    if not path.is_file():
        raise FileNotFoundError(f"类目字典不存在：{path}")
    category = json.loads(path.read_text(encoding="utf-8"))
    return color_capability(category)["options"]


def category_color_capability(category_id: str) -> dict:
    path = CATEGORY_DIR / f"{category_id}.json"
    if not path.is_file():
        raise FileNotFoundError(f"类目字典不存在：{path}")
    return color_capability(json.loads(path.read_text(encoding="utf-8")))


def resolve_category_id(given: str | None, store, product_rid: str) -> str:
    """类目 cid：显式给了就用；否则取商品「类目」字段行的值（ERP 唯一候选或人工确认后的类目）。"""
    if given:
        return given
    cid = (store.read_field_rows(product_rid).get("类目") or {}).get("值")
    if not cid:
        raise CliError("商品还没有确定类目，先完成类目识别后再做颜色归一")
    return str(cid)


def build(args, exec) -> dict:
    store = make_store(args.base_token, exec)
    cap = category_color_capability(resolve_category_id(args.category, store, args.product))
    alias = json.loads(ALIAS_FILE.read_text(encoding="utf-8"))
    rows = store.read_skus(args.product)
    plan = plan_color_changes(rows, cap["options"], alias, cap["allow_custom"], cap["disable_add"])
    if args.dry_run:
        return plan
    plan.update(apply_color_changes(store, args.product, plan))
    return plan


def main(argv: list[str] | None = None, exec=None) -> int:
    p = argparse.ArgumentParser(description="A 段颜色归一化")
    p.add_argument("--product", required=True, help="商品 record_id")
    p.add_argument("--category", help="可省：叶子类目 category_id，默认取商品「类目」字段行")
    p.add_argument("--base-token", help="可省：默认用 bootstrap 记下的 Base")
    p.add_argument("--dry-run", action="store_true", help="只输出计划，不写 Base")
    args = p.parse_args(argv)
    return run(lambda: build(args, exec),
               code=lambda r: 0 if args.dry_run or not (r.get("pending") or r.get("failed")) else 1)


if __name__ == "__main__":
    sys.exit(main())
