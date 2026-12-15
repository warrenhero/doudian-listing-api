"""类目资产工具：按二级类目分组全部服装叶子、同步类目字典、预检类目能力。

    python -X utf8 scripts/prep/cli/sync_category_assets.py --build-list \
        --source ../../../docs/抖店字段/template --list resources/config/common-categories.json
    python -X utf8 scripts/prep/cli/sync_category_assets.py --sync \
        --source ../../../docs/抖店字段/template --out references/draft/categories \
        --list resources/config/common-categories.json
    python -X utf8 scripts/prep/cli/sync_category_assets.py --audit \
        --out references/draft/category-capabilities.json

common-categories.json 现为「服装」一级类目下全部 180 个叶子，按二级类目分组，与 categories_index.json 一一对应。
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

GROUP_NAMES = ("女装", "男装", "童装", "内衣裤袜", "运动户外服装", "特殊服装", "服装配饰", "儿童配饰")


def select_categories(index: list[dict]) -> dict[str, list[int]]:
    """服装一级类目下全部叶子，按二级类目（path[1]）分组；其他一级类目忽略。"""
    groups = {name: [] for name in GROUP_NAMES}
    for entry in index:
        path = str(entry["path"]).split(" > ")
        if len(path) >= 3 and path[0] == "服装" and path[1] in groups:
            groups[path[1]].append(entry["category_id"])
    return groups


def sync_categories(source: Path, out_dir: Path, groups: dict[str, list[int]]) -> dict:
    out_dir.mkdir(parents=True, exist_ok=True)
    copied, missing = 0, []
    for ids in groups.values():
        for cid in ids:
            src = Path(source) / "categories" / f"{cid}.json"
            if not src.is_file():
                missing.append(cid)
                continue
            shutil.copy2(src, out_dir / f"{cid}.json")
            copied += 1
    return {"copied": copied, "missing": missing}


def audit_categories(categories_dir: Path) -> dict:
    rows = []
    for f in sorted(Path(categories_dir).glob("*.json")):
        c = json.loads(f.read_text(encoding="utf-8"))
        dims = {d["name"]: d for d in (c.get("spec") or {}).get("dimensions") or []}
        col, size = dims.get("颜色分类"), dims.get("尺码大小")
        color_values = len((col or {}).get("values") or [])
        size_values = len((size or {}).get("values") or [])
        suspect = bool((not col and size_values == 0) or (size and size_values == 0)
                       or (col and color_values == 0))
        rows.append({
            "category_id": c["category_id"],
            "path": " > ".join(c["path"]),
            "has_color": bool(col),
            "color_values": color_values,
            "has_size": bool(size),
            "size_values": size_values,
            "disable_add": bool((c.get("spec") or {}).get("limits", {}).get("disable_add")),
            "suspect_stale": suspect,
        })
    return {"categories": rows, "summary": {
        "total": len(rows),
        "no_color": sum(1 for r in rows if not r["has_color"]),
        "suspect_stale": sum(1 for r in rows if r["suspect_stale"]),
        "empty_size": sum(1 for r in rows if r["has_size"] and r["size_values"] == 0),
        "disable_add": sum(1 for r in rows if r["disable_add"]),
    }}


def main() -> None:
    p = argparse.ArgumentParser(description="类目字典同步与预检")
    p.add_argument("--build-list", action="store_true", help="从 categories_index.json 生成服装叶子类目清单")
    p.add_argument("--sync", action="store_true", help="按清单复制类目字典")
    p.add_argument("--audit", action="store_true", help="预检类目颜色/尺码能力")
    p.add_argument("--source", help="docs/抖店字段/template 目录")
    p.add_argument("--list", help="常用类目清单 JSON 路径")
    p.add_argument("--out", help="输出目录或文件")
    p.add_argument("--categories", default="references/draft/categories", help="已同步的字典目录")
    a = p.parse_args()

    if sum(bool(x) for x in (a.build_list, a.sync, a.audit)) != 1:
        raise SystemExit("必须且只能指定 --build-list / --sync / --audit 之一")

    if a.build_list:
        if not a.source or not a.list:
            raise SystemExit("--build-list 需要 --source 和 --list")
        index = json.loads((Path(a.source) / "categories_index.json").read_text(encoding="utf-8"))
        groups = select_categories(index)
        Path(a.list).parent.mkdir(parents=True, exist_ok=True)
        Path(a.list).write_text(json.dumps(groups, ensure_ascii=False, indent=1), encoding="utf-8")
        print(json.dumps({"groups": {k: len(v) for k, v in groups.items()},
                          "total": sum(len(v) for v in groups.values())}, ensure_ascii=False))
    elif a.sync:
        if not a.source or not a.out or not a.list:
            raise SystemExit("--sync 需要 --source、--out 和 --list")
        groups = json.loads(Path(a.list).read_text(encoding="utf-8"))
        print(json.dumps(sync_categories(Path(a.source), Path(a.out), groups), ensure_ascii=False))
    else:
        if not a.out:
            raise SystemExit("--audit 需要 --out")
        result = audit_categories(Path(a.categories))
        Path(a.out).parent.mkdir(parents=True, exist_ok=True)
        Path(a.out).write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
        print(json.dumps(result["summary"], ensure_ascii=False))


if __name__ == "__main__":
    main()
