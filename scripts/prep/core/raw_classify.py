"""原图分类：识别清单解析与宿主多模态分类回复校验（纯标准库）。"""
from pathlib import Path
from typing import Any

# 与 doudian-product-images 识别清单一致的英文用途 id；
# unknown 映射为空串，表示「明确未识别」，validate_folder 会跳过而不是回退成主图。
PURPOSE_USES = {
    "main": "主图",
    "white_bg": "白底图",
    "detail": "细节图",
    "wash_label": "水洗标",
    "model_size": "模特尺码图",
    "spec": "规格图",
    "unknown": "",
}
PURPOSE_NAMES = {k: (v or "未识别") for k, v in PURPOSE_USES.items()}
UNKNOWN_DIR = "未识别"

_PURPOSE_ALIASES = {pid: pid for pid in PURPOSE_USES}
_PURPOSE_ALIASES.update({PURPOSE_NAMES[pid]: pid for pid in PURPOSE_USES})
_PURPOSE_ALIASES["未识别"] = "unknown"

_LEGACY_USES = ("主图", "白底图", "细节图", "模特尺码图", "规格图", "水洗标", "材质图")
_DERIVED_USES = ("主图3x4", "细节图3x4", "模特尺码图3x4")


def parse_identify(data: Any) -> dict:
    """解析识别清单，返回 {format, purposes: {文件: 中文用途或 ""}, spec_colors, errors}。"""
    out = {"format": None, "purposes": {}, "spec_colors": {}, "errors": []}
    if not isinstance(data, dict):
        out["errors"].append("识别清单不是 JSON 对象")
        return out
    purposes = data.get("purposes")
    items = data.get("items")
    if isinstance(purposes, dict):
        out["format"] = "purposes"
        for name, value in purposes.items():
            if not isinstance(name, str) or not name:
                continue
            pid = _PURPOSE_ALIASES.get(value.strip()) if isinstance(value, str) else None
            if pid is None:
                out["errors"].append(f"未知用途：{name}={value}")
                continue
            out["purposes"][name] = "" if pid == "unknown" else PURPOSE_USES[pid]
        raw_colors = data.get("spec_colors")
        if isinstance(raw_colors, dict):
            for name, color in raw_colors.items():
                if isinstance(name, str) and isinstance(color, str) and color.strip():
                    out["spec_colors"][name] = color.strip()
        selection = data.get("selection")
        groups = selection.get("colors") if isinstance(selection, dict) else None
        if isinstance(groups, list):
            for group in groups:
                if not isinstance(group, dict):
                    continue
                color, images = group.get("name"), group.get("images")
                if not isinstance(color, str) or not color.strip() or not isinstance(images, list):
                    continue
                for name in images:
                    if (name in out["purposes"] and out["purposes"][name] == "规格图"
                            and name not in out["spec_colors"]):
                        out["spec_colors"][name] = color.strip()
    elif isinstance(items, list):
        out["format"] = "items"
        for item in items:
            if not isinstance(item, dict):
                continue
            name, use = item.get("file"), item.get("usage")
            if not isinstance(name, str) or not name:
                continue
            if use in ("未识别", "unknown"):
                out["purposes"][name] = ""
            elif use in _DERIVED_USES:
                continue
            elif use in _LEGACY_USES:
                out["purposes"][name] = use
            else:
                out["errors"].append(f"未知用途：{name}={use}")
    else:
        out["errors"].append("缺少 purposes 或 items")
    return out


def normalize_reply(reply: Any, raw_names: list[str], colors: list[str]) -> dict:
    """校验并规范化分类回复，返回 {purposes: {原文件名: purpose_id}, spec_colors}。"""
    if not isinstance(reply, dict):
        raise ValueError("分类回复必须是 JSON 对象")
    images = reply.get("images")
    if not isinstance(images, list) or not images:
        raise ValueError("分类回复缺少非空 images 列表")
    colors = [str(c) for c in colors or []]

    by_lower = {n.lower(): n for n in raw_names}
    stems: dict[str, list[str]] = {}
    for n in raw_names:
        stems.setdefault(Path(n).stem.lower(), []).append(n)

    def canonical(value: Any) -> str | None:
        if not isinstance(value, str) or not value.strip():
            return None
        base = Path(value.strip().replace("\\", "/")).name
        if base.lower() in by_lower:
            return by_lower[base.lower()]
        cands = stems.get(Path(base).stem.lower(), [])
        return cands[0] if len(cands) == 1 else None

    errors: list[str] = []
    purposes: dict[str, str] = {}
    spec_colors: dict[str, str] = {}
    for item in images:
        if not isinstance(item, dict):
            errors.append(f"分类回复项格式错误：{item!r}")
            continue
        raw = canonical(item.get("file"))
        if raw is None:
            errors.append(f"分类结果包含不存在的图片：{item.get('file')}")
            continue
        if raw in purposes:
            errors.append(f"分类结果重复：{raw}")
            continue
        value = item.get("purpose")
        pid = _PURPOSE_ALIASES.get(value.strip()) if isinstance(value, str) else None
        if pid is None:
            errors.append(f"未知用途：{raw}={value}")
            continue
        purposes[raw] = pid
        if pid != "spec":
            continue
        color = item.get("color")
        color = str(color).strip() if color is not None else ""
        if color:
            if colors and color not in colors:
                errors.append(f"规格图 {raw} 的颜色「{color}」不在 ERP 颜色列表：{'、'.join(colors)}")
            else:
                spec_colors[raw] = color
        elif len(colors) == 1:
            spec_colors[raw] = colors[0]
        elif len(colors) > 1:
            errors.append(f"规格图 {raw} 缺少 color（ERP 颜色：{'、'.join(colors)}）")

    missing = [n for n in raw_names if n not in purposes]
    if missing:
        errors.append("未分类的图片：" + "、".join(missing))
    if not errors and "main" not in purposes.values():
        errors.append("分类结果没有主图(main)，请重看图片后重新回复")
    if errors:
        raise ValueError("；".join(errors))
    return {"purposes": purposes, "spec_colors": spec_colors}
