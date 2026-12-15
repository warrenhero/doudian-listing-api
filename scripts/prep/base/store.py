"""Base 存储层：所有表读写经 LarkRunner；字段名取自 base-contract.json 与 lab-base-schema.json。"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from core.merge import merge_cell

from .runner import MAX_BATCH, BaseError, LarkRunner

PAGE = 200
_CELL_KEYS = ("值", "来源", "置信度", "证据", "状态")


def _link(rid: str) -> list[dict]:
    return [{"id": rid}]


def _flt(*conds: list) -> str:
    return json.dumps({"logic": "and", "conditions": list(conds)}, ensure_ascii=False)


def _unwrap(v: Any) -> Any:
    """单选字段读出为 ["x"]，取其唯一值。"""
    return v[0] if isinstance(v, list) and len(v) == 1 and isinstance(v[0], str) else v


def _empty(v: Any) -> bool:
    return v in (None, "")


def _image_size(path: Path) -> dict:
    try:
        from PIL import Image  # 可选依赖
        with Image.open(path) as im:
            return {"宽度": im.width, "高度": im.height}
    except Exception:
        return {}


class BaseStore:
    def __init__(self, runner: LarkRunner, base_token: str, tables: dict[str, str]):
        self.r, self.base, self.t = runner, base_token, tables

    # ---- 底层读写 ----
    def _cmd(self, cmd: str, table: str, *extra: str) -> dict:
        return self.r.run(["base", cmd, "--base-token", self.base, "--table-id", self.t[table], *extra])

    def _rows(self, table: str, flt: str | None = None) -> list[dict]:
        out, offset = [], 0
        while True:
            extra = ["--limit", str(PAGE), "--offset", str(offset)]
            if flt:
                extra += ["--filter-json", flt]
            d = self._cmd("+record-list", table, *extra)["data"]
            ids, rows, names = d["record_id_list"], d["data"], d["fields"]
            if len(ids) != len(rows):
                raise BaseError("Base 矩阵与 record_id 数量不一致")
            out += [dict(zip(names, row), record_id=rid) for row, rid in zip(rows, ids)]
            if not d["has_more"]:
                return out
            if not rows:
                raise BaseError("分页无推进")
            offset += len(rows)

    def _create(self, table: str, records: list[dict]) -> list[str]:
        ids: list[str] = []
        for i in range(0, len(records), MAX_BATCH):
            chunk = records[i:i + MAX_BATCH]
            body = json.dumps({"create_records": chunk}, ensure_ascii=False)
            d = self._cmd("+record-batch-create", table, "--json", body)["data"]
            if len(d["record_id_list"]) != len(chunk):
                raise BaseError("批量新增返回的 record_id 数量不符")
            ids += d["record_id_list"]
        return ids

    def _update(self, table: str, updates: dict[str, dict]) -> None:
        items = list(updates.items())
        for i in range(0, len(items), MAX_BATCH):
            body = json.dumps({"update_records": dict(items[i:i + MAX_BATCH])}, ensure_ascii=False)
            self._cmd("+record-batch-update", table, "--json", body)

    def _find(self, table: str, *conds: list) -> dict | None:
        rows = self._rows(table, _flt(*conds))
        if len(rows) > 1:
            raise BaseError(f"{table} 业务键重复: {conds}")
        return rows[0] if rows else None

    # ---- 部署信息（Base ID 显示在表里，并触发初始化完成通知）----
    def record_deployment(self, base_url: str, operator_open_id: str | None, stamp: str) -> bool:
        """本 Base 的 Base ID 还没记录就写一行（新增记录触发通知）；已有则不再写，返回是否新写。"""
        if self._rows("deployment", _flt(["Base ID", "==", self.base])):
            return False
        cells = {"Base ID": self.base, "Base链接": base_url, "提示词写法": f"Base ID：{self.base}",
                 "记录时间": stamp}
        if operator_open_id:
            cells["操作员"] = [{"id": operator_open_id}]
        self._create("deployment", [cells])
        return True

    # ---- 批次 / 商品 ----
    def ensure_batch(self, batch_no: str, shop: str | None, operator_open_id: str) -> str:
        found = self._find("batches", ["批次号", "==", batch_no])
        if found:
            return found["record_id"]
        cells = {"批次号": batch_no, "执行运营": [{"id": operator_open_id}]}
        if shop:  # 店铺由 B 段按登录态读取，这里没有就不写
            cells["目标店铺"] = shop
        return self._create("batches", [cells])[0]

    def upsert_product(self, batch_rid: str, style_code: str, name: str, category: str) -> str:
        found = self._find("products", ["款式键", "==", style_code], ["批次", "intersects", _link(batch_rid)])
        if found:
            return found["record_id"]
        return self._create("products", [{"款式键": style_code, "商品名称": name, "类目": category,
                                          "批次": _link(batch_rid)}])[0]

    def get_product(self, product_rid: str) -> dict:
        rows = self._rows_by_id("products", product_rid)
        if not rows:
            raise BaseError(f"商品不存在: {product_rid}")
        return rows[0]

    def _rows_by_id(self, table: str, rid: str) -> list[dict]:
        d = self._cmd("+record-get", table, "--record-id", rid)["data"]
        return [dict(zip(d["fields"], row), record_id=r) for row, r in zip(d["data"], d["record_id_list"])]

    def list_products(self, batch_rid: str) -> list[dict]:
        return self._rows("products", _flt(["批次", "intersects", _link(batch_rid)]))

    def set_product_flag(self, product_rid: str, name: str, value: Any) -> None:
        self._update("products", {product_rid: {name: value}})

    # ---- 款字段行 ----
    def read_field_rows(self, product_rid: str) -> dict[str, dict]:
        out = {}
        for r in self._rows("fields", _flt(["款", "intersects", _link(product_rid)])):
            out[r["字段键"]] = {"record_id": r["record_id"], "值": r.get("值"), "来源": _unwrap(r.get("来源")),
                                "置信度": r.get("置信度"), "证据": r.get("证据"), "状态": _unwrap(r.get("状态")),
                                "字段名": r.get("字段名"), "必填": r.get("必填")}
        return out

    def write_field_rows(self, product_rid: str, rows: list[dict], sources: list[str]) -> dict:
        keys = [r["字段键"] for r in rows]
        dup = next((k for k in keys if keys.count(k) > 1), None)
        if dup is not None:
            raise ValueError(f"write_field_rows 内字段键重复: {dup}")
        existing = self.read_field_rows(product_rid)
        creates: list[dict] = []
        updates: dict[str, dict] = {}
        skipped = 0
        for row in rows:
            cur = existing.get(row["字段键"])
            patch = self._plan_row(cur, row, sources)
            if patch is None:
                skipped += 1
            elif cur is None:
                creates.append(self._cells(row, product_rid))
            else:
                updates[cur["record_id"]] = patch
        if creates:
            self._create("fields", creates)
        if updates:
            self._update("fields", updates)
        return {"created": len(creates), "updated": len(updates), "skipped": skipped}

    def mark_pending(self, product_rid: str, keys, evidence: str) -> list[str]:
        """已有值的行改成「待确认」，值不动，只改状态与证据。"""
        existing = self.read_field_rows(product_rid)
        updates, marked = {}, []
        for key in keys:
            cur = existing.get(key)
            if not cur or _empty(cur.get("值")):
                continue
            updates[cur["record_id"]] = {"状态": ["待确认"], "证据": evidence}
            marked.append(key)
        if updates:
            self._update("fields", updates)
        return marked

    @staticmethod
    def _cells(row: dict, product_rid: str | None = None) -> dict:
        cells = {"字段键": row["字段键"], "字段名": row.get("字段名", row["字段键"]), "值": row.get("值"),
                 "来源": [row["来源"]] if row.get("来源") else None, "置信度": row.get("置信度"),
                 "必填": bool(row.get("必填")), "状态": [row["状态"]], "证据": row.get("证据", "")}
        if product_rid:
            cells["款"] = _link(product_rid)
        return cells

    def _plan_row(self, cur: dict | None, row: dict, sources: list[str]) -> dict | None:
        """返回需写入的单元格（新建时为非 None 即可），无需写入返回 None。"""
        if cur is None:
            return self._cells(row)
        if _empty(row.get("值")):
            # 空值绝不覆盖已有值；仅当已有行也为空且状态变化（如 缺失 → 待确认）才更新
            if not _empty(cur["值"]) or row.get("状态") == cur["状态"]:
                return None
            return {"状态": [row["状态"]]}
        old = {"value": cur["值"], "source": cur["来源"]}
        new = {"value": row["值"], "source": row.get("来源")}
        if merge_cell(old, new, sources) is not new:
            return None
        cells = self._cells(row)
        changed = {k: v for k, v in cells.items() if k in _CELL_KEYS and v != self._current(cur, k)}
        return changed or None

    @staticmethod
    def _current(cur: dict, key: str) -> Any:
        v = cur.get(key)
        return [v] if key in ("来源", "状态") and isinstance(v, str) else v

    # ---- SKU / 素材 / 流水 ----
    def write_skus(self, product_rid: str, skus: list[dict]) -> int:
        """SKU 原始信息以 ERP 为准：缺的行新增，已有行的颜色/尺码与 ERP 不同则改成 ERP 值。返回新增行数。"""
        existing = {str(r.get("商品编码")): r for r in self._rows("sku_images", _flt(["关联商品", "intersects", _link(product_rid)]))}
        new, seen, updates = [], set(), {}
        for s in skus:
            code = str(s["merchant_code"])  # 文本保存，保留前导零（调用方须以字符串传入）
            color, size = s.get("color", ""), s.get("size", "")
            if code in seen:
                continue
            seen.add(code)
            cur = existing.get(code)
            if cur is None:
                new.append({"商品编码": code, "关联商品": _link(product_rid), "颜色": color, "尺码": size})
            elif str(cur.get("颜色") or "") != color or str(cur.get("尺码") or "") != size:
                updates[cur["record_id"]] = {"颜色": color, "尺码": size}
        if updates:
            self._update("sku_images", updates)
        if new:
            self._create("sku_images", new)
        return len(new)

    def add_asset(self, product_rid: str, kind: str, path: str, base_dir: str | None = None) -> str:
        """只登记元数据，不上传文件、不写附件字段。"""
        p = Path(path)
        sha = hashlib.sha256(p.read_bytes()).hexdigest()
        rel = (p.relative_to(base_dir) if base_dir else p).as_posix()
        found = self._find("assets", ["关联商品", "intersects", _link(product_rid)], ["内容SHA256", "==", sha])
        if found:
            return found["record_id"]
        cells = {"素材键": p.name, "图片用途": kind, "来源证据": rel, "内容SHA256": sha,
                 "关联商品": _link(product_rid), **_image_size(p)}
        return self._create("assets", [cells])[0]

    def list_assets(self, product_rid: str) -> list[dict]:
        return self._rows("assets", _flt(["关联商品", "intersects", _link(product_rid)]))

    def read_skus(self, product_rid: str) -> list[dict]:
        return self._rows("sku_images", _flt(["关联商品", "intersects", _link(product_rid)]))

    def update_sku_color(self, product_rid: str, code: str, color: str) -> int:
        """按商品编码改一行颜色；编码不唯一或无匹配则不改。"""
        rows = self.read_skus(product_rid)
        target = [r for r in rows if str(r.get("商品编码")) == str(code)]
        if len(target) != 1:
            return 0
        self._update("sku_images", {target[0]["record_id"]: {"颜色": color}})
        return 1

    def add_log(self, entry: dict) -> None:
        cells = {"流水键": entry["title"], "技术证据": json.dumps(entry, ensure_ascii=False)}
        if entry.get("product_rid"):
            cells["关联商品"] = _link(entry["product_rid"])
        self._create("runs", [cells])
