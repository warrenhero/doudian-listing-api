"""开跑前校验项目文件夹：python scripts/cli/validate_folder.py --folder <项目文件夹>

输出 FolderReport 的 JSON；有阻塞项时非 0 退出，阻塞原因写 stderr。
"""
from __future__ import annotations

import argparse
import os
import sys
from dataclasses import asdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from cli._common import CliError, run  # noqa: E402
from ingest.folder import validate_folder  # noqa: E402


def check(folder: str) -> dict:
    if not os.path.isdir(folder):
        raise CliError(f"项目文件夹不存在或不是目录: {folder}")
    return asdict(validate_folder(folder))


def main(argv: list[str] | None = None, exec=None) -> int:
    p = argparse.ArgumentParser(description="校验项目文件夹")
    p.add_argument("--folder", required=True)
    args = p.parse_args(argv)

    def code(report: dict) -> int:
        if report["ok"]:
            return 0
        print("阻塞: " + "；".join(report["blocks"]), file=sys.stderr)
        return 2

    return run(lambda: check(args.folder), code)


if __name__ == "__main__":
    sys.exit(main())
