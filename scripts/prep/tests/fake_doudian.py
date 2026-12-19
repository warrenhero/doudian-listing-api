#!/usr/bin/env python3
"""Test double for the live Doudian category APIs, backed by the legacy fixture JSONs.

Only tests use this module; production A-stage code reads everything from the live APIs/cache.
"""
from __future__ import annotations

import copy
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
CATEGORIES = ROOT / "references" / "draft" / "categories"
INDEX = ROOT / "resources" / "config" / "categories_index.json"

_TYPE = {"composition": "multi_value_measure", "search": "select", "single": "select",
         "multi": "multi_select", "text": "text", "measure": "measure"}
_ID_KEYS = ("first", "second", "third", "fourth")


def _load_category(cid: int) -> dict:
    return json.loads((CATEGORIES / f"{cid}.json").read_text(encoding="utf-8"))


def _schema(cat: dict) -> dict:
    data = []
    for prop in cat.get("properties") or []:
        kind = prop.get("input")
        item = {
            "property_id": int(prop["id"]),
            "property_name": prop["name"],
            "type": _TYPE.get(kind, "text"),
            "required": 1 if prop.get("required") else 0,
            "diy_type": 1 if prop.get("allow_custom") else 0,
            "options": [{"value_id": i + 1, "name": o["name"]}
                        for i, o in enumerate(prop.get("options") or [])],
        }
        if kind == "composition":
            templates = []
            for tmpl in prop.get("composition") or []:
                modules = []
                for i, mod in enumerate(tmpl.get("modules") or []):
                    modules.append({
                        "module_id": i + 1,
                        "input_type": mod.get("input_type"),
                        "values": [{"value_name": o} for o in mod.get("options") or []],
                        "units": [{"unit_id": u.get("value"), "unit_name": u.get("label")}
                                  for u in mod.get("unit_options") or []],
                    })
                templates.append({"template_id": len(templates) + 1, "value_modules": modules})
            item["measure_templates"] = templates
        data.append(item)
    return {"tpl_type": 2, "data": data}


def _rule(cat: dict) -> dict:
    details = []
    for i, dim in enumerate((cat.get("spec") or {}).get("dimensions") or []):
        details.append({
            "sell_property_id": 2752 + i,
            "sell_property_name": dim["name"],
            "support_diy": bool(dim.get("allow_custom")),
            "property_values": [{"sell_property_value_id": j + 1, "sell_property_value_name": v["name"]}
                                for j, v in enumerate(dim.get("values") or [])],
        })
    size_dims = (cat.get("size_table") or {})
    return {
        "product_spec_rule": {
            "support_property_diy": not bool((cat.get("spec") or {}).get("limits", {}).get("disable_add")),
            "required_spec_details": details,
        },
        "component_template_rule": {
            "support_template_sub_type": "clothing",
            "size_dimensions": {
                "useful_dimensions": size_dims.get("useful_dimensions") or [],
                "other_dimensions": size_dims.get("other_dimensions") or [],
            },
        },
    }


class FakeDoudian:
    _tree_cache = None

    def __init__(self):
        self.calls = []
        self._categories = {}
        self._tree = self._build_tree()

    @classmethod
    def _build_tree(cls) -> dict[int, list[dict]]:
        if cls._tree_cache is not None:
            return copy.deepcopy(cls._tree_cache)
        index = json.loads(INDEX.read_text(encoding="utf-8"))
        tree: dict[int, list[dict]] = {0: []}
        seen = set()

        def add(parent: int, cid: int, name: str, is_leaf: bool) -> None:
            tree.setdefault(parent, [])
            key = (parent, cid)
            if key in seen:
                return
            seen.add(key)
            tree[parent].append({"id": cid, "name": name, "is_leaf": is_leaf, "enable": True})

        for entry in index:
            cid = int(entry["category_id"])
            parts = entry["path"].split(" > ")
            cat = _load_category(cid)
            ids = cat.get("ids") or {}
            parent = 0
            for i, name in enumerate(parts):
                if i == len(parts) - 1:
                    add(parent, cid, name, True)
                else:
                    nid = int(ids.get(_ID_KEYS[i]))
                    add(parent, nid, name, False)
                    parent = nid
        cls._tree_cache = tree
        return copy.deepcopy(tree)

    def _category(self, cid: int) -> dict:
        if cid not in self._categories:
            self._categories[cid] = _load_category(cid)
        return self._categories[cid]

    def api(self, method, path, data=None, *, dry_run=False):
        self.calls.append((method, path, copy.deepcopy(data)))
        if path == "/shop/getShopCategory":
            return copy.deepcopy(self._tree.get(int(data["cid"]), []))
        if path == "/product/getCatePropertyV2":
            return _schema(self._category(int(data["category_leaf_id"])))
        if path == "/product/getProductUpdateRule":
            return _rule(self._category(int(data["category_id"])))
        raise AssertionError(f"unexpected api {path}")
