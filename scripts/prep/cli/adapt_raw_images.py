"""原图兜底适配：python scripts/prep/cli/adapt_raw_images.py --product R --folder F [--base-token T]

仅当 03_成图 没有任何成品图时，把 01_原始资料 原图按识别清单做成平台合规的保真副本，
写到 02_图片处理/04_加工中间/适配/。Base 颜色（normalize_colors 之后）用于对齐规格图文件名。
"""
from __future__ import annotations

import argparse
import os
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from cli._common import CliError, load_config, make_store, run  # noqa: E402
from core.raw_adapt import adapt_folder  # noqa: E402
from ingest.folder import (  # noqa: E402
    ADAPTED_DIR, RAW_DIR, erp_styles, has_final_images, list_raw_images, read_identify)


def _one(value) -> str:
    """Base 文本字段可能返回字符串或 [{text}] 数组，统一取字符串。"""
    if isinstance(value, list):
        value = value[0] if value else ""
    if isinstance(value, dict):
        value = value.get("text") or value.get("name") or ""
    return "" if value is None else str(value).strip()


def _alias_color(raw: str, alias: dict) -> str:
    if raw in alias:
        return str(alias[raw])
    parts = [p.strip() for p in re.split(r"\s*[/／]\s*", raw) if p.strip()]
    return "/".join(str(alias.get(p, p)) for p in parts)


def build(args, exec) -> dict:
    folder = os.path.abspath(args.folder)
    if not os.path.isdir(folder):
        raise CliError(f"项目文件夹不存在或不是目录: {args.folder}")
    if has_final_images(folder):
        return {"adapted": False, "skipped": "03_成图 已有成品图，不做原图适配", "warnings": []}

    warnings: list[str] = []
    path, parsed = read_identify(folder, warnings)
    raw_names = list_raw_images(folder)
    if not path or parsed["errors"] or any(n not in parsed["purposes"] for n in raw_names):
        raise CliError("缺少覆盖全部原图的识别清单，先完成原图分类"
                       "（prepare_raw_classify.py → apply_raw_classify.py）")
    if not raw_names:
        raise CliError("01_原始资料 下没有可分类的原图")

    store = make_store(args.base_token, exec, folder=folder)
    sku_rows = store.read_skus(args.product)
    colors = list(dict.fromkeys(c for r in sku_rows if (c := _one(r.get("颜色")))))
    alias = load_config("color-alias.json")
    raw_to_base: dict[str, str] = {}
    styles = erp_styles(folder)
    if styles and len(styles) == 1:
        by_code = {}
        for row in sku_rows:
            code, color = _one(row.get("商品编码")), _one(row.get("颜色"))
            if code and color:
                by_code[code] = color
        for sku in styles[0].get("skus") or []:
            raw = str(sku.get("color") or "").strip()
            if not raw:
                continue
            base = by_code.get(str(sku.get("merchant_code") or "").strip())
            if base:
                raw_to_base[raw] = base
            elif raw not in raw_to_base:
                raw_to_base[raw] = _alias_color(raw, alias)
    else:
        warnings.append("ERP 款式不唯一或解析失败，规格图颜色按识别清单原始值与颜色别名表推断")
    for raw in parsed["spec_colors"].values():
        if raw and raw not in raw_to_base:
            raw_to_base[raw] = _alias_color(raw, alias)

    out_dir = os.path.join(folder, *ADAPTED_DIR.split("/"))
    try:
        res = adapt_folder(
            folder=folder, raw_dir=os.path.join(folder, RAW_DIR), purposes=parsed["purposes"],
            spec_colors=parsed["spec_colors"], colors=colors, raw_to_base=raw_to_base,
            out_dir=out_dir)
    except ImportError as exc:
        raise CliError("缺少 Pillow，请先安装：pip install pillow") from exc
    warnings.extend(res["warnings"])
    return {
        "adapted": True,
        "out_dir": out_dir,
        "counts": res["counts"],
        "files": res["files"],
        "spec_by_color": res["spec_by_color"],
        "warnings": warnings,
    }


def main(argv: list[str] | None = None, exec=None) -> int:
    p = argparse.ArgumentParser(description="原图保真适配（03_成图 全空时）")
    p.add_argument("--base-token", help="可省：默认用 bootstrap 记下的 Base")
    p.add_argument("--product", required=True, help="商品 record_id")
    p.add_argument("--folder", required=True)
    args = p.parse_args(argv)
    return run(lambda: build(args, exec))


if __name__ == "__main__":
    sys.exit(main())
