"""图片编排：python scripts/cli/plan_media.py --base-token T --product <rid> --folder F

按 `03_成图/`（缺则回退 `01_原始资料/`）的图片 + 面料材质（主材质 → 养护图）+
通用图库（提示图、售前须知、洗护方式；售后图由 B 段按包邮字段选）
生成主图与商详图序，写到本地 `F/02_图片处理/01_识别/media-plan.json` 并输出。不上传任何图片；
跳过的图（如缺细节图/模特尺码图）回写到商品表"图片待补说明"。

通用图只记路径，不复制：优先取款目录同级的 `_通用图/`，缺失时回退技能自带的 `resources/shared/`；
两边都没有的图记跳过并在「图片待补说明」里告警，不拿别的图顶替。
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from cli._common import (COMMON_DIR, IDENTIFY_DIR, SHARED, CliError, atomic_write_text,  # noqa: E402
                         load_config, make_store, run)
from cli.generate_title import material_of  # noqa: E402
from core.care import pick_care_images  # noqa: E402
from core.media_plan import plan_media  # noqa: E402
from ingest.folder import validate_folder  # noqa: E402

# 通用图库（商品素材库/_通用图/）内的相对路径
COMMON_FILES = {
    "提示图": "提示图/提示图_每款.jpg",
    "售前须知": "售前须知/2.售前须知.jpg",
    "洗护方式": "洗护方式/3.洗护方式.jpg",
}
# 技能自带布局：新库缺该图时回退
SHARED_FILES = {
    "提示图": "提示图/提示图 每款.jpg",
    "售前须知": "详情图/售前须知.jpg",
    "洗护方式": "详情图/洗护方式.jpg",
}


def common_root(folder: str) -> Path | None:
    """款目录同级的 _通用图/；不存在返回 None。"""
    p = Path(folder).resolve().parent / COMMON_DIR
    return p if p.is_dir() else None


def _one(value) -> str:
    """Base 文本字段可能返回字符串或 [{text}] 数组，统一取字符串。"""
    if isinstance(value, list):
        value = value[0] if value else ""
    if isinstance(value, dict):
        value = value.get("text") or value.get("name") or ""
    return "" if value is None else str(value).strip()


def common_image(folder: str, use: str) -> Path | None:
    root = common_root(folder)
    if root:
        p = root / COMMON_FILES[use]
        if p.is_file():
            return p
    p = SHARED / SHARED_FILES[use]
    return p if p.is_file() else None


def care_roots(folder: str) -> list[Path]:
    """养护图候选目录：_通用图/养护图 优先，缺项回退 resources/shared/养护图。"""
    roots = []
    root = common_root(folder)
    if root:
        roots.append(root / "养护图")
    roots.append(SHARED / "养护图")
    return roots


def build(args, exec) -> dict:
    if not os.path.isdir(args.folder):
        raise CliError(f"项目文件夹不存在或不是目录: {args.folder}")
    store = make_store(args.base_token, exec, folder=args.folder)
    material = material_of(store, args.product)
    care = pick_care_images(material, load_config("care-map.json"))
    shared = {use: str(p) for use in COMMON_FILES if (p := common_image(args.folder, use))}
    colors = list(dict.fromkeys(
        c for r in store.read_skus(args.product) if (c := _one(r.get("颜色")))
    ))
    plan = plan_media(validate_folder(args.folder).images, care, shared,
                      care_roots=care_roots(args.folder), colors=colors)

    out_dir = Path(args.folder) / IDENTIFY_DIR
    path = out_dir / "media-plan.json"
    atomic_write_text(path, json.dumps(plan, ensure_ascii=False, indent=2))

    note = ("跳过: " + "、".join(plan["skipped"])) if plan["skipped"] else ""
    if not plan["main"]:
        note = "主图无图（ERP 图片未导出），请补主图；" + note
    if store.get_product(args.product).get("图片待补说明") != note:
        store.set_product_flag(args.product, "图片待补说明", note)
    return {"material": material, "care": care, "plan": plan, "saved_to": str(path)}


def main(argv: list[str] | None = None, exec=None) -> int:
    p = argparse.ArgumentParser(description="主图与商详图序")
    p.add_argument("--base-token", help="可省：默认用 bootstrap 记下的 Base")
    p.add_argument("--product", required=True, help="商品 record_id")
    p.add_argument("--folder", required=True)
    args = p.parse_args(argv)
    return run(lambda: build(args, exec))


if __name__ == "__main__":
    sys.exit(main())
