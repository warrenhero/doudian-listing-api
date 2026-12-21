"""原图保真适配（Pillow）：缩略图、居中裁切/等比缩放与适配清单。"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil

DETAIL_MAX_W = 1290
DETAIL_MIN_W = 620
DETAIL_MAX_H = 2000
# 与 B 段 check_images.MATERIAL_MAX_BYTES 一致：素材中心单张 <3MiB
DETAIL_MAX_BYTES = 3 * 1024 * 1024
ADAPT_USES = ("主图", "细节图", "模特尺码图", "白底图", "规格图")
MANIFEST_NAME = "适配清单.json"


def make_thumbnail(src: str, dst: str, edge: int = 768, quality: int = 80) -> list[int]:
    """生成分类用缩略图（长边 edge、JPEG），返回输出 [宽, 高]。"""
    from PIL import Image, ImageOps

    with Image.open(src) as im:
        im = ImageOps.exif_transpose(im)
        if im.mode in ("RGBA", "LA") or (im.mode == "P" and "transparency" in im.info):
            rgba = im.convert("RGBA")
            bg = Image.new("RGB", rgba.size, (255, 255, 255))
            bg.paste(rgba, mask=rgba.split()[-1])
            im = bg
        elif im.mode != "RGB":
            im = im.convert("RGB")
        im.thumbnail((edge, edge), Image.Resampling.LANCZOS)
        w, h = im.size
        os.makedirs(os.path.dirname(os.path.abspath(dst)), exist_ok=True)
        im.save(dst, "JPEG", quality=quality, optimize=True)
    return [w, h]


def _natural_key(name: str):
    return [(0, int(t), "") if t.isdigit() else (1, 0, t.lower()) for t in re.split(r"(\d+)", name)]


def _sha256(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _open_rgb(src: str):
    from PIL import Image, ImageOps

    with Image.open(src) as raw:
        im = ImageOps.exif_transpose(raw)
        if im.mode in ("RGBA", "LA") or (im.mode == "P" and "transparency" in im.info):
            rgba = im.convert("RGBA")
            bg = Image.new("RGB", rgba.size, (255, 255, 255))
            bg.paste(rgba, mask=rgba.split()[-1])
            return bg
        return im.convert("RGB") if im.mode != "RGB" else im.copy()


def _save_jpeg(im, dst: str, quality: int) -> None:
    os.makedirs(os.path.dirname(os.path.abspath(dst)), exist_ok=True)
    im.save(dst, "JPEG", quality=quality, optimize=True)


def square_center(src: str, dst: str, size: int = 1200, quality: int = 90) -> list[int]:
    """居中裁切 1:1 并输出 size×size JPEG，返回 [宽, 高]。"""
    from PIL import Image, ImageOps

    im = _open_rgb(src)
    out = ImageOps.fit(im, (size, size), method=Image.Resampling.LANCZOS, centering=(0.5, 0.5))
    _save_jpeg(out, dst, quality)
    return [size, size]


def detail_fit(src: str, dst: str, quality: int = 90) -> list[int]:
    """等比缩放到商详尺寸窗口（宽 620–1290、高 ≤2000、<5MB），不裁切，返回 [宽, 高]。"""
    from PIL import Image

    im = _open_rgb(src)
    w, h = im.size
    scale = 1.0
    if w > DETAIL_MAX_W or h > DETAIL_MAX_H:
        scale = min(DETAIL_MAX_W / w, DETAIL_MAX_H / h)
    elif w < DETAIL_MIN_W:
        scale = DETAIL_MIN_W / w
        if h * scale > DETAIL_MAX_H:
            scale = DETAIL_MAX_H / h
    if scale != 1.0:
        w, h = max(1, round(w * scale)), max(1, round(h * scale))
        im = im.resize((w, h), Image.Resampling.LANCZOS)
    _save_jpeg(im, dst, quality)
    q = quality
    while os.path.getsize(dst) >= DETAIL_MAX_BYTES and q > 70:
        q = max(70, q - 6)
        _save_jpeg(im, dst, q)
    return [w, h]


def detail_square(src: str, dst: str, quality: int = 90) -> list[int]:
    """细节图/模特尺码图：等比缩进 620–1290 的正方形白底画布，不裁切内容。

    plan_media 会把第一张细节图和模特尺码图放进主图轮播，B 段 check_images 对 main 按 1:1 校验，
    同时商详又要求宽 620–1290、高 ≤2000；两者同时满足只能留白补成正方形。
    """
    from PIL import Image

    im = _open_rgb(src)
    w, h = im.size
    longest = max(w, h)
    scale = 1.0
    if longest > DETAIL_MAX_W:
        scale = DETAIL_MAX_W / longest
    elif longest < DETAIL_MIN_W:
        scale = DETAIL_MIN_W / longest
    nw, nh = max(1, round(w * scale)), max(1, round(h * scale))
    if scale != 1.0:
        im = im.resize((nw, nh), Image.Resampling.LANCZOS)
    side = max(nw, nh)
    canvas = Image.new("RGB", (side, side), (255, 255, 255))
    canvas.paste(im, ((side - nw) // 2, (side - nh) // 2))
    _save_jpeg(canvas, dst, quality)
    q = quality
    while os.path.getsize(dst) >= DETAIL_MAX_BYTES and q > 70:
        q = max(70, q - 6)
        _save_jpeg(canvas, dst, q)
    return [side, side]


def safe_color(color: str) -> str:
    return str(color).replace("/", "-").replace("／", "-").replace("\\", "-").strip()


def _image_size(path: str) -> list[int]:
    from PIL import Image

    with Image.open(path) as im:
        return [im.width, im.height]


def _readable(path: str) -> bool:
    from PIL import Image

    try:
        with Image.open(path) as im:
            im.load()
        return True
    except Exception:
        return False


def adapt_folder(folder: str, raw_dir: str, purposes: dict[str, str], spec_colors: dict[str, str],
                 colors: list[str], raw_to_base: dict[str, str], out_dir: str) -> dict:
    """按识别清单规划并生成保真适配副本；幂等（manifest 比对），清理计划外旧文件。"""
    folder = os.path.abspath(folder)
    raw_dir = os.path.abspath(raw_dir)
    out_root = os.path.abspath(out_dir)
    warnings: list[str] = []

    by_use: dict[str, list[str]] = {}
    for name in sorted(purposes, key=_natural_key):
        use = purposes[name]
        if use in ADAPT_USES:
            by_use.setdefault(use, []).append(name)

    def source_path(name: str) -> str | None:
        path = os.path.join(raw_dir, name)
        if not os.path.isfile(path):
            warnings.append(f"原图不存在，已跳过: {name}")
            return None
        path = os.path.abspath(path)
        if not _readable(path):
            warnings.append(f"原图无法读取，已跳过: {name}")
            return None
        return path

    def rel_folder(path: str) -> str:
        return os.path.relpath(path, folder).replace(os.sep, "/")

    plan: list[dict] = []

    def add(use: str, source: str, out_rel: str, operation: str, color: str | None = None):
        plan.append({"use": use, "source": source, "out_abs": os.path.join(out_root, *out_rel.split("/")),
                     "operation": operation, "color": color})

    main_sources: list[str] = []
    for name in by_use.get("主图", []):
        src = source_path(name)
        if src:
            main_sources.append(src)
            add("主图", src, f"主图/{len(main_sources):02d}_主图.jpg", "center_crop_square")
    detail_sources: list[str] = []
    for name in by_use.get("细节图", []):
        src = source_path(name)
        if src:
            detail_sources.append(src)
            add("细节图", src, f"细节图/{len(detail_sources):02d}_细节图.jpg", "fit_detail")
    model_sources: list[str] = []
    for name in by_use.get("模特尺码图", []):
        src = source_path(name)
        if src:
            model_sources.append(src)
            add("模特尺码图", src, f"模特尺码图/{len(model_sources):02d}_模特尺码图.jpg", "fit_detail")

    white: list[tuple[str, str]] = []
    for name in by_use.get("白底图", []):
        src = source_path(name)
        if src:
            white.append((name, src))
    if white:
        add("白底图", white[0][1], "白底图/白底图.jpg", "center_crop_square")
        if len(white) > 1:
            warnings.append(f"白底图只取第一张，已忽略: {'、'.join(n for n, _ in white[1:])}")

    colors = [str(c).strip() for c in colors if str(c).strip()]
    chosen: dict[str, str] = {}
    for name in by_use.get("规格图", []):
        raw_color = str(spec_colors.get(name) or "").strip()
        base_color = raw_to_base.get(raw_color) if raw_color else None
        if base_color is None and raw_color in colors:
            base_color = raw_color
        if base_color is None and len(colors) == 1:
            base_color = colors[0]
        if base_color is None and not colors and raw_color:
            base_color = raw_color
        if base_color is None:
            warnings.append(f"规格图 {name} 无法对应到颜色（{raw_color or '未指定颜色'}），已忽略")
            continue
        if colors and base_color not in colors:
            warnings.append(f"规格图 {name} 的颜色「{base_color}」不在本款颜色列表，已忽略")
            continue
        if base_color in chosen:
            warnings.append(f"颜色「{base_color}」有多张规格图，已忽略: {name}")
            continue
        src = source_path(name)
        if not src:
            continue
        chosen[base_color] = name
        add("规格图", src, f"规格图/{safe_color(base_color)}.jpg", "center_crop_square", color=base_color)

    for color in colors:
        if color in chosen:
            continue
        if len(colors) == 1 and main_sources:
            add("规格图", main_sources[0], f"规格图/{safe_color(color)}.jpg", "main_fallback",
                color=color)
            warnings.append("规格图未识别，单色款用主图副本顶替")
        else:
            warnings.append(f"规格图缺 {color}")

    manifest_path = os.path.join(out_root, MANIFEST_NAME)
    old_items: dict[str, dict] = {}
    if os.path.isfile(manifest_path):
        try:
            with open(manifest_path, encoding="utf-8") as f:
                old = json.load(f)
            for it in old.get("items") or []:
                if isinstance(it, dict) and isinstance(it.get("output"), str):
                    old_items[it["output"]] = it
        except (OSError, ValueError):
            old_items = {}

    items: list[dict] = []
    files: dict[str, list[str]] = {}
    spec_by_color: dict[str, str] = {}
    done: set[str] = set()
    for p in plan:
        out_abs = p["out_abs"]
        rel_out = rel_folder(out_abs)
        source = p["source"]
        try:
            source_sha = _sha256(source)
            old = old_items.get(rel_out)
            keep = bool(
                old and old.get("source_sha256") == source_sha
                and old.get("operation") == p["operation"]
                and os.path.isfile(out_abs)
                and _sha256(out_abs) == old.get("output_sha256"))
            if keep:
                action = "kept"
                size = old.get("size")
                if not isinstance(size, list) or len(size) != 2:
                    size = _image_size(out_abs)
            else:
                os.makedirs(os.path.dirname(out_abs), exist_ok=True)
                if p["operation"] == "center_crop_square":
                    size = square_center(source, out_abs)
                elif p["operation"] == "fit_detail":
                    size = detail_square(source, out_abs)
                else:
                    main_outs = [q["out_abs"] for q in plan
                                 if q["use"] == "主图" and os.path.normcase(q["out_abs"]) in done]
                    if not main_outs:
                        raise OSError("主图适配副本不存在")
                    shutil.copyfile(main_outs[0], out_abs)
                    size = _image_size(out_abs)
                action = "generated"
            out_sha = _sha256(out_abs)
        except ImportError:
            raise
        except Exception as exc:
            warnings.append(f"适配失败，已跳过: {os.path.basename(source)}（{exc}）")
            continue
        item = {
            "use": p["use"], "source": rel_folder(source), "source_sha256": source_sha,
            "output": rel_out, "operation": p["operation"], "size": size,
            "output_sha256": out_sha, "action": action,
        }
        items.append(item)
        done.add(os.path.normcase(out_abs))
        files.setdefault(p["use"], []).append(rel_out)
        if p["use"] == "规格图" and p.get("color"):
            spec_by_color[p["color"]] = rel_out

    if os.path.isdir(out_root):
        for root, dirs, names in os.walk(out_root, topdown=False):
            for fn in names:
                full = os.path.abspath(os.path.join(root, fn))
                if os.path.normcase(full) == os.path.normcase(manifest_path):
                    continue
                if os.path.normcase(full) not in done:
                    os.remove(full)
            for d in dirs:
                try:
                    os.rmdir(os.path.join(root, d))
                except OSError:
                    pass

    if items:
        os.makedirs(out_root, exist_ok=True)
        manifest = {"items": items, "spec_by_color": spec_by_color, "warnings": warnings}
        with open(manifest_path, "w", encoding="utf-8") as f:
            json.dump(manifest, f, ensure_ascii=False, indent=2)

    return {
        "items": items,
        "files": files,
        "spec_by_color": spec_by_color,
        "warnings": warnings,
        "counts": {use: len(paths) for use, paths in files.items()},
    }
