"""素材库扫描：把款目录按名称排序，挑出第一个还没建好草稿的款。

判定「已处理」只看 Base 商品表：资料状态=已确认 且 草稿状态=草稿已保存。
Base 读不到时按全部未处理返回（调用方给 warning），不阻断首次使用。
"""
from __future__ import annotations

from pathlib import Path

from ingest.folder import FINAL_DIR, RAW_DIR

# `_通用图`、`_商品图片模板` 这类下划线开头的是共用目录，不是款
SKIP_PREFIX = "_"
# 生图 skill 跑完后 01_原始资料 可能被清空，此时以 03_成图 判断是否款目录
STYLE_MARKERS = (RAW_DIR, FINAL_DIR)
DONE_STATES = ("已确认", "草稿已保存")


def _one(v):
    return v[0] if isinstance(v, list) and v else v


def list_dirs(root: str | Path) -> list[Path]:
    root = Path(root)
    if not root.is_dir():
        raise ValueError(f"素材库目录不存在：{root}")
    return [p for p in sorted(root.iterdir(), key=lambda p: p.name)
            if p.is_dir() and not p.name.startswith(SKIP_PREFIX)]


def is_style_dir(folder: Path) -> bool:
    return any((folder / name).is_dir() for name in STYLE_MARKERS)


def product_states(store) -> dict[str, dict]:
    """款式键 → {资料状态, 草稿状态}。"""
    out = {}
    for row in store._rows("products"):
        code = row.get("款式键")
        if not code:
            continue
        out[str(code)] = {"资料状态": _one(row.get("资料状态")), "草稿状态": _one(row.get("草稿状态"))}
    return out


def scan(root: str | Path, states: dict[str, dict], erp_codes: dict[str, str] | None = None) -> dict:
    """返回 {total, done, pending, skipped, selected}。done 按目录名排列。

    states / erp_codes 都以目录名为键；目录名不是改款编码时，待处理项的 style_code 用 ERP 编码。
    """
    erp_codes = erp_codes or {}
    dirs = list_dirs(root)
    skipped = [d.name for d in dirs if not is_style_dir(d)]
    styles = [d for d in dirs if is_style_dir(d)]
    done = [d.name for d in styles
            if states.get(d.name, {}).get("资料状态") == DONE_STATES[0]
            and states.get(d.name, {}).get("草稿状态") == DONE_STATES[1]]
    done_set = set(done)
    pending = [{"style_code": erp_codes.get(d.name) or d.name, "path": str(d).replace("\\", "/"),
                "folder": str(d).replace("\\", "/")}
               for d in styles if d.name not in done_set]
    return {"total": len(styles), "done": done, "pending": pending,
            "skipped": skipped, "selected": pending[0] if pending else None}
