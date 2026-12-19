"""生成标题：python scripts/prep/cli/generate_title.py --base-token T --product <rid>

模板与槽位来自 resources/config/rules-seed.json（经 core.rules.load_rules 读取）；
材质 = 面料材质 字段行里占比最高的成分；商品名称按「xx同款」前缀拆成 明星同款 与 衣服特征
（前缀缺省时整段算衣服特征）。写商品表"标题"，输出 {"title","missing"}。
材质变化（apply_ocr / 运营改材质）后须重新运行。
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from cli._common import make_store, run  # noqa: E402
from core.care import main_material  # noqa: E402
from core.rules import load_rules  # noqa: E402
from core.title import render_title, split_name  # noqa: E402
from ingest.erp_excel import parse_fabric_text  # noqa: E402


def material_of(store, rid: str) -> str | None:
    """面料材质 行（如 "44.6%棉 55.4%低弹丝"）-> 主材质名；待确认/缺失返回 None。"""
    row = store.read_field_rows(rid).get("面料材质") or {}
    return main_material(parse_fabric_text(row.get("值") or "")) if row.get("状态") == "已填" else None


def generate(args, exec) -> dict:
    store = make_store(args.base_token, exec)
    title_rules = load_rules()["title"]
    name = " ".join(str(store.get_product(args.product).get("商品名称") or "").split())
    star, feature = split_name(name)
    slots = dict(title_rules["slots"], 材质=material_of(store, args.product), 衣服特征=feature)
    if not slots.get("明星同款"):  # rules-seed 未填时，从商品名称的同款前缀里取
        slots["明星同款"] = star
    result = render_title(title_rules["template"], slots)
    store.set_product_flag(args.product, "标题", result.text)
    optional = ("明星同款", "爆款词")  # rules-seed 未填时留空，不算缺项
    return {"title": result.text, "missing": [m for m in result.missing if m not in optional]}


def main(argv: list[str] | None = None, exec=None) -> int:
    p = argparse.ArgumentParser(description="生成标题")
    p.add_argument("--base-token", help="可省：默认用 bootstrap 记下的 Base")
    p.add_argument("--product", required=True, help="商品 record_id")
    args = p.parse_args(argv)
    return run(lambda: generate(args, exec))


if __name__ == "__main__":
    sys.exit(main())
