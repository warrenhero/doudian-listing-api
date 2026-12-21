"""原图兜底准备：python scripts/prep/cli/prepare_raw_classify.py --folder F [--batch B]

03_成图 全空时判断是否需要先对 01_原始资料 原图分类；需要时生成缩略图、图片列表、
ERP 颜色与提示词路径，交给宿主多模态模型看图后由 apply_raw_classify.py 落盘。
"""
from __future__ import annotations

import argparse
import os
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from cli._common import INTERMEDIATE_DIR, CliError, run  # noqa: E402
from core.raw_adapt import make_thumbnail  # noqa: E402
from ingest.folder import (  # noqa: E402
    RAW_DIR, erp_styles, has_final_images, latest_identify_path, list_raw_images, read_identify)

PROMPT = "references/prep/classify-raw-prompt.md"
THUMB_DIR = f"{INTERMEDIATE_DIR}/缩略图"


def _erp_colors(folder: str, warnings: list[str]) -> list[str]:
    styles = erp_styles(folder)
    if not styles:
        warnings.append("未能从 ERP 解析颜色，规格图颜色需在回复中人工给出")
        return []
    if len(styles) != 1:
        warnings.append(f"ERP 有 {len(styles)} 个款式，无法确定本款颜色，规格图颜色需在回复中人工给出")
        return []
    colors: list[str] = []
    for sku in styles[0].get("skus") or []:
        color = str(sku.get("color") or "").strip()
        if color and color not in colors:
            colors.append(color)
    return colors


def _reusable_identify(folder: str, raw_names: list[str], colors: list[str],
                       warnings: list[str]) -> str | None:
    path = latest_identify_path(folder)
    if not path:
        return None
    _, parsed = read_identify(folder, warnings)
    if parsed["errors"]:
        return None
    purposes = parsed["purposes"]
    raw_set = set(raw_names)
    if any(n not in purposes for n in raw_names):
        return None
    if not any(purposes.get(n) == "主图" for n in raw_names):
        return None
    if parsed.get("format") == "items" and len(colors) > 1:
        return None
    if len(colors) > 1:
        spec_colors = parsed["spec_colors"]
        for name in raw_names:
            if purposes.get(name) != "规格图":
                continue
            color = spec_colors.get(name)
            if not color or color not in colors:
                return None
    stale = [n for n in purposes if n not in raw_set]
    if stale:
        warnings.append(f"识别清单包含不存在的旧图片，已忽略: {'、'.join(stale)}")
    return path


def _thumb_name(name: str, used: set[str]) -> str:
    stem, ext = Path(name).stem, Path(name).suffix.lstrip(".").lower()
    candidate = f"{stem}.jpg"
    if candidate.lower() in used:
        candidate = f"{stem}-{ext}.jpg"
    n = 2
    while candidate.lower() in used:
        candidate = f"{stem}-{ext}-{n}.jpg"
        n += 1
    used.add(candidate.lower())
    return candidate


def _make_thumbs(folder: str, images: list[str], warnings: list[str]) -> list[dict]:
    out_dir = os.path.join(folder, *THUMB_DIR.split("/"))
    thumbs: list[dict] = []
    used: set[str] = set()
    pil_missing = False
    for name in images:
        src = os.path.abspath(os.path.join(folder, RAW_DIR, name))
        if pil_missing:
            thumbs.append({"file": name, "thumb": src})
            continue
        dst = os.path.join(out_dir, _thumb_name(name, used))
        try:
            os.makedirs(out_dir, exist_ok=True)
            make_thumbnail(src, dst)
            thumbs.append({"file": name, "thumb": os.path.abspath(dst)})
        except ImportError:
            pil_missing = True
            warnings.append("缺少 Pillow，无法生成缩略图，改为直接查看原图（pip install pillow）")
            thumbs.append({"file": name, "thumb": src})
        except Exception as exc:
            warnings.append(f"缩略图生成失败，改为直接查看原图: {name}（{exc}）")
            thumbs.append({"file": name, "thumb": src})
    return thumbs


def build(args) -> dict:
    folder = os.path.abspath(args.folder)
    if not os.path.isdir(folder):
        raise CliError(f"项目文件夹不存在或不是目录: {args.folder}")
    batch = args.batch or datetime.now().strftime("%Y%m%d-%H%M%S")
    warnings: list[str] = []
    final_empty = not has_final_images(folder)
    images = list_raw_images(folder, warnings)
    colors: list[str] = []
    reused: str | None = None
    need_classify = False
    thumbs: list[dict] = []
    if final_empty:
        colors = _erp_colors(folder, warnings)
        if not images:
            warnings.append("01_原始资料 下没有可分类的原图")
        else:
            reused = _reusable_identify(folder, images, colors, warnings)
            need_classify = reused is None
            if need_classify:
                thumbs = _make_thumbs(folder, images, warnings)
    return {
        "folder": folder,
        "final_empty": final_empty,
        "need_classify": need_classify,
        "batch": batch,
        "raw_dir": os.path.join(folder, RAW_DIR),
        "images": images,
        "thumbs": thumbs,
        "colors": colors,
        "prompt": PROMPT,
        "reused_identify": reused,
        "warnings": warnings,
    }


def main(argv: list[str] | None = None, exec=None) -> int:
    p = argparse.ArgumentParser(description="原图兜底准备（03_成图 全空时判断是否需分类）")
    p.add_argument("--folder", required=True)
    p.add_argument("--batch", help="批次号；apply_raw_classify.py 传同一个")
    args = p.parse_args(argv)
    return run(lambda: build(args))


if __name__ == "__main__":
    sys.exit(main())
