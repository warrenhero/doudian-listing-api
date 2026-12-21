"""原图分类落盘：python scripts/prep/cli/apply_raw_classify.py --folder F --reply <回复文件> [--batch B]

校验宿主模型的分类回复，写 `02_图片处理/01_识别/识别清单_<批次>.json`（purposes 格式），
并把原图复制到 `02_图片处理/02_已分类/<中文用途>/`。校验失败非 0 退出，不写任何文件。
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from cli._common import CLASSIFIED_DIR, IDENTIFY_DIR, CliError, read_json_file, run  # noqa: E402
from core.raw_classify import PURPOSE_NAMES, UNKNOWN_DIR, normalize_reply  # noqa: E402
from ingest.folder import RAW_DIR, erp_styles, list_raw_images  # noqa: E402


def _sha256(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _erp_colors(folder: str, warnings: list[str]) -> list[str]:
    styles = erp_styles(folder)
    if not styles:
        warnings.append("未能从 ERP 解析颜色，规格图颜色未做列表校验")
        return []
    if len(styles) != 1:
        warnings.append(f"ERP 有 {len(styles)} 个款式，无法确定本款颜色，规格图颜色未做列表校验")
        return []
    colors: list[str] = []
    for sku in styles[0].get("skus") or []:
        color = str(sku.get("color") or "").strip()
        if color and color not in colors:
            colors.append(color)
    return colors


def build(args) -> dict:
    folder = os.path.abspath(args.folder)
    if not os.path.isdir(folder):
        raise CliError(f"项目文件夹不存在或不是目录: {args.folder}")
    batch = args.batch or datetime.now().strftime("%Y%m%d-%H%M%S")
    if not re.fullmatch(r"[0-9A-Za-z_-]+", batch):
        raise CliError(f"批次号不合法（只允许字母、数字、下划线、横线）: {batch}")
    try:
        reply = read_json_file(args.reply)
    except (OSError, ValueError) as exc:
        raise CliError(f"回复文件读取失败: {exc}") from exc

    raw_names = list_raw_images(folder)
    if not raw_names:
        raise CliError("01_原始资料 下没有可分类的原图")
    warnings: list[str] = []
    colors = _erp_colors(folder, warnings)
    try:
        norm = normalize_reply(reply, raw_names, colors)
    except ValueError as exc:
        raise CliError(str(exc)) from exc
    purposes = norm["purposes"]
    spec_colors = norm["spec_colors"]

    classified_dir = os.path.join(folder, *CLASSIFIED_DIR.split("/"))
    plan = []
    for name in raw_names:
        purpose = purposes[name]
        use_dir = PURPOSE_NAMES.get(purpose) or UNKNOWN_DIR
        plan.append((name, purpose, os.path.join(classified_dir, use_dir, name)))

    classified = []
    for name, purpose, dst in plan:
        src = os.path.join(folder, RAW_DIR, name)
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        if os.path.isfile(dst) and _sha256(dst) == _sha256(src):
            action = "kept"
        else:
            shutil.copy2(src, dst)
            action = "copied"
        classified.append({"file": name, "purpose": purpose, "dst": dst, "action": action})

    unknown = [n for n in raw_names if purposes[n] == "unknown"]
    counts: dict[str, int] = {}
    for name in raw_names:
        label = PURPOSE_NAMES[purposes[name]]
        counts[label] = counts.get(label, 0) + 1
    if unknown:
        warnings.append(f"有 {len(unknown)} 张原图识别为未识别，已跳过")
    specs = [n for n in raw_names if purposes[n] == "spec"]
    if len(colors) == 1 and not specs:
        warnings.append("未识别到规格图，后续适配会用主图副本顶替（单色款）")
    if len(colors) > 1:
        got = {spec_colors.get(n) for n in specs}
        for color in colors:
            if color not in got:
                warnings.append(f"规格图缺 {color}（多色款不顶替）")

    payload = {
        "batch": batch,
        "source": "raw-classify",
        "purposes": {n: purposes[n] for n in raw_names},
        "spec_colors": spec_colors,
        "unknown": unknown,
        "classified": classified,
    }
    identify_dir = os.path.join(folder, *IDENTIFY_DIR.split("/"))
    os.makedirs(identify_dir, exist_ok=True)
    ident_path = os.path.join(identify_dir, f"识别清单_{batch}.json")
    with open(ident_path, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
    return {
        "identify_list": ident_path,
        "batch": batch,
        "counts": counts,
        "purposes": payload["purposes"],
        "spec_colors": spec_colors,
        "unknown": unknown,
        "warnings": warnings,
    }


def main(argv: list[str] | None = None, exec=None) -> int:
    p = argparse.ArgumentParser(description="校验并落盘原图分类回复")
    p.add_argument("--folder", required=True)
    p.add_argument("--reply", required=True, help="宿主模型回复的 JSON 文件")
    p.add_argument("--batch", help="与 prepare_raw_classify.py 相同的批次号")
    args = p.parse_args(argv)
    return run(lambda: build(args))


if __name__ == "__main__":
    sys.exit(main())
