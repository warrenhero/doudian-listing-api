"""看图/OCR 上传副本：python scripts/cli/make_vision_proxy.py --folder F [--tier 0|1|2]

按用途选图（类目=主图首张、水洗标≤3、看图≤5），生成适度缩小的 JPEG 副本到
<F>/02_图片处理/04_加工中间/vision/，输出绝对路径供宿主 Read。原件不改；副本只在本机。
上传失败时用 --tier 1/2 降档重生成（长边 ×0.75/×0.5），不要回退原片。
缺 Pillow 时退回原片并给 warnings（会慢，但不阻断）。
"""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from cli._common import INTERMEDIATE_DIR, CliError, run  # noqa: E402
from core.vision_proxy import TIERS, build_proxy, select_inputs  # noqa: E402
from ingest.folder import validate_folder  # noqa: E402


def build(args) -> dict:
    if not os.path.isdir(args.folder):
        raise CliError(f"项目文件夹不存在或不是目录: {args.folder}")
    images = validate_folder(args.folder).images
    picks = select_inputs(images)
    # 新结构下路径首段是 03_成图 / 01_原始资料，用途要靠反查，不能从路径推断
    usage_of = {rel: use for use, rels in images.items() for rel in rels}
    out_dir = os.path.join(args.folder, INTERMEDIATE_DIR, "vision")
    warnings: list[str] = []
    items: dict[str, dict] = {}  # 相对路径 -> 副本信息（类目与看图共用同一张）

    def proxy_of(rel: str) -> str:
        if rel not in items:
            src = os.path.join(args.folder, *rel.split("/"))
            usage = usage_of.get(rel, "主图")
            try:
                items[rel] = build_proxy(src, out_dir, usage, args.tier)
            except ImportError:
                warnings.append("缺 Pillow，看图直接用原片（体积大，可能超时）；可安装 Pillow 后重跑")
                items[rel] = {"src": src, "proxy": src, "bytes": os.path.getsize(src), "passthrough": True}
        return os.path.abspath(items[rel]["proxy"])

    result = {k: [proxy_of(r) for r in v] for k, v in picks.items()}
    result["tier"] = args.tier
    result["bytes_total"] = sum(i["bytes"] for i in items.values())
    result["items"] = [{"rel": r, **i} for r, i in items.items()]
    result["warnings"] = warnings
    return result


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="看图/OCR 上传副本")
    p.add_argument("--folder", required=True)
    p.add_argument("--tier", type=int, default=0, choices=range(len(TIERS)), help="0 默认；1/2 上传失败后降档")
    args = p.parse_args(argv)
    return run(lambda: build(args))


if __name__ == "__main__":
    sys.exit(main())
