"""登记本款素材：python scripts/cli/register_assets.py --base-token T --product <rid> --folder F

只把项目文件夹里各图片目录的文件登记到"素材原件"表：文件名、用途（目录名）、本地相对路径、sha256、宽高。
不上传任何文件到飞书/云端；重复运行按 sha256 去重。
"""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from cli._common import CliError, make_store, run  # noqa: E402
from ingest.folder import validate_folder  # noqa: E402


def register(args, exec) -> dict:
    if not os.path.isdir(args.folder):
        raise CliError(f"项目文件夹不存在或不是目录: {args.folder}")
    store = make_store(args.base_token, exec, folder=args.folder)
    ids = []
    for kind, paths in validate_folder(args.folder).images.items():
        for rel in paths:
            ids.append(store.add_asset(args.product, kind, os.path.join(args.folder, rel), base_dir=args.folder))
    return {"registered": len(ids), "record_ids": ids}


def main(argv: list[str] | None = None, exec=None) -> int:
    p = argparse.ArgumentParser(description="登记本款素材（只登记元数据，不上传）")
    p.add_argument("--base-token", help="可省：默认用 bootstrap 记下的 Base")
    p.add_argument("--product", required=True, help="商品 record_id")
    p.add_argument("--folder", required=True)
    args = p.parse_args(argv)
    return run(lambda: register(args, exec))


if __name__ == "__main__":
    sys.exit(main())
