"""读 ERP 入 Base：python scripts/cli/ingest_erp.py --folder F [--shop 店铺] [--operator <open_id>] [--base-token T]

--operator 缺省 = 当前 lark-cli 登录用户；--base-token 缺省 = bootstrap 记下的 Base。

先跑开跑前校验（有阻塞即退出，不写 Base）；批次号 = 款式编码（一个文件夹一个批次一个商品）。
写入：批次、商品、SKU（商家编码按文本）、来源=ERP 的字段行（货号/ERP 有值的看图类字段/材质）、
类目行（一律 待确认）。ERP 图片只记录锚点，不导出、不上传。
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from cli._common import (MATERIAL_SOURCES, SOURCES, CliError, category_candidates,  # noqa: E402
                         category_locked, category_row, current_open_id, erp_accessory_text, erp_fabric_text,
                         erp_parts, load_config, make_store, material_rows, rules_file_for, run, write_binding)
from core.category import pick_category  # noqa: E402
from core.materials import validate_parts  # noqa: E402
from ingest.erp_excel import parse_erp_workbook  # noqa: E402
from ingest.folder import validate_folder  # noqa: E402

# ERP 精简/完整版可直接取的字段（设计 §5：① 类及"ERP 完整版有值则取 ERP"的项）
ERP_FIELD_KEYS = ("裙型", "腰型", "裙长", "闭合方式", "适用季节", "组合件数")


def erp_row(key: str, value, evidence: str = "ERP") -> dict:
    return {"字段键": key, "字段名": key, "值": str(value), "来源": "ERP", "置信度": None,
            "必填": False, "状态": "已填", "证据": evidence}


def ingest(args, exec) -> dict:
    if not os.path.isdir(args.folder):
        raise CliError(f"项目文件夹不存在或不是目录: {args.folder}")
    report = validate_folder(args.folder)
    if not report.ok:
        raise CliError("文件夹校验未通过: " + "；".join(report.blocks))
    style = parse_erp_workbook(report.erp_path, load_config("erp-mapping.json"))[0]
    code, fields = style["style_code"], style["fields"]
    category_text = str(fields.get("类目") or fields.get("分类") or "")

    operator = args.operator or current_open_id(exec)
    store = make_store(args.base_token, exec, folder=args.folder)
    batch = store.ensure_batch(code, args.shop, operator)
    rid = store.upsert_product(batch, code, fields.get("商品名称") or code, category_text)

    facts = json.dumps({"ERP": fields, "ERP图片锚点": style["image_refs"],
                        "ERP文件": os.path.basename(report.erp_path)}, ensure_ascii=False, default=str)
    main_src = "主图/" if report.images.get("主图") else "ERP图片（仅记录锚点，未导出）"
    product = store.get_product(rid)
    patch = {k: v for k, v in (("源事实JSON", facts), ("主图来源", main_src)) if product.get(k) != v}
    for name, value in patch.items():
        store.set_product_flag(rid, name, value)
    ops = product.get("执行运营") or []  # 通知接收人必须是人员字段，这里补一份（批次表已有）
    if not any((x.get("id") if isinstance(x, dict) else x) == operator for x in ops):
        store.set_product_flag(rid, "执行运营", [{"id": operator}])

    skus_created = store.write_skus(rid, style["skus"])

    rows = [erp_row("货号", code, "ERP 款式编码")]
    rows += [erp_row(k, fields[k]) for k in ERP_FIELD_KEYS if fields.get(k) is not None]
    cands = category_candidates(category_text)
    pick = pick_category(cands, None, load_config("rules-seed.json")["vision_threshold"], source="ERP")
    if not category_locked(store, rid):  # 重跑不撤销运营确认
        rows.append(category_row(pick))
    written = store.write_field_rows(rid, rows, SOURCES)

    material = {"errors": [], "unmapped": []}
    text = erp_fabric_text(fields)
    if text:
        parts = erp_parts(text)
        checked = validate_parts(parts)
        material = {"errors": checked["errors"], "unmapped": parts["unmapped"]}
        if checked["ok"]:
            store.write_field_rows(rid, material_rows(checked["parts"], "ERP", f"ERP 面料成分: {text}"),
                                   MATERIAL_SOURCES)

    accessory = erp_accessory_text(fields)
    if accessory:
        store.write_field_rows(rid, [erp_row("辅料材质", accessory, "ERP 辅料/袋里")], SOURCES)

    # 记在本机：紧接着跑 B 段时，款式、文件夹、该款 Base 不用用户再给
    last = {"style_code": code, "folder": os.path.abspath(args.folder), "base_token": store.base}
    if args.shop:
        last["shop"] = args.shop
    write_binding(last_batch=last, active={"folder": Path(args.folder).name, "style_code": code})

    cat_value = (store.read_field_rows(rid).get("类目") or {}).get("值")
    return {"batch_record_id": batch, "products": [{"record_id": rid, "style_code": code}],
            "skus_created": skus_created, "fields": written,
            "category": {"value": cat_value, "erp_text": category_text,
                         "candidates": cands, "needs_vision": not cat_value,
                         "rules_file": rules_file_for(store, rid)},
            "material_errors": material["errors"], "unmapped_sections": material["unmapped"],
            "warnings": report.warnings}


def main(argv: list[str] | None = None, exec=None) -> int:
    p = argparse.ArgumentParser(description="读 ERP 入 Base")
    p.add_argument("--base-token", help="可省：默认用 bootstrap 记下的 Base")
    p.add_argument("--folder", required=True)
    p.add_argument("--shop", help="可省：店铺由 B 段按登录态读取；给了才写进批次表「目标店铺」")
    p.add_argument("--operator", help="执行运营 open_id（缺项通知对象）；可省：默认当前登录的飞书用户")
    args = p.parse_args(argv)
    return run(lambda: ingest(args, exec))


if __name__ == "__main__":
    sys.exit(main())
