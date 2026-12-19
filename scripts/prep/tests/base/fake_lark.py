"""内存版 lark-cli：模拟 base +record-list / +record-batch-create / +record-batch-update / +record-get，
以及建表/字段/视图：+table-list / +table-create / +field-list / +field-create / +view-list /
+view-create / +view-set-filter / +view-set-group、+workflow-list/get/create/update/enable/disable
（workflow 的服务端改写行为取自 references/workflow-capability.md 的真机记录；形状取自 lark-base skill 的 field-create / view 参考）。

返回形状与真实 CLI 一致：{"ok": true, "data": {"data": [[...]], "fields": [...],
"field_id_list": [...], "record_id_list": [...], "has_more": bool}}。
所有收到的命令都记录在 self.commands（不含 lark-cli 前缀之外的任何处理）。
"""
from __future__ import annotations

import json
import os
from itertools import count

MAX_BATCH = 200
BOOL_FLAGS = {"i-have-read-guide", "yes", "without-content"}
GUIDE_TYPES = {"formula", "lookup"}  # 真实 CLI 要求这两类字段带 --i-have-read-guide


class FakeLark:
    def __init__(self, page_cap: int | None = None):
        self.page_cap = page_cap  # 模拟服务端单页上限，用于测试分页
        self.tables: dict[str, dict] = {}
        self.commands: list[list[str]] = []
        self.bodies: list[tuple[str, str, dict]] = []  # (命令, table_id, 解析后的 --json)
        self._seq = count(1)
        self.create_id_key = "workflow_id"  # 测试可改为 "id"，模拟 create 响应用 id
        self.workflows: dict[str, dict] = {}  # workflow_id -> 服务端视角的完整定义（含 status）

    # ---- 对外接口 ----
    def __call__(self, argv: list[str]) -> tuple[int, str, str]:
        self.commands.append(list(argv))
        cmd = argv[2]
        flags = self._parse(argv[3:])
        handler = {
            "+record-list": self._list,
            "+record-get": self._get,
            "+record-batch-create": self._create,
            "+record-batch-update": self._update,
            "+table-list": self._table_list,
            "+table-create": self._table_create,
            "+field-list": self._field_list,
            "+field-create": self._field_create,
            "+view-list": self._view_list,
            "+view-create": self._view_create,
            "+view-set-filter": self._view_set_filter,
            "+view-set-group": self._view_set_group,
            "+view-set-visible-fields": self._view_set_visible,
            "+view-get-visible-fields": self._view_get_visible,
            "+base-get": self._base_get,
            "+workflow-list": self._wf_list,
            "+workflow-get": self._wf_get,
            "+workflow-create": self._wf_create,
            "+workflow-update": self._wf_update,
            "+workflow-enable": self._wf_enable,
            "+workflow-disable": self._wf_disable,
        }.get(cmd)
        if handler is None:
            return 0, json.dumps({"ok": False, "error": f"unsupported: {cmd}"}), ""
        try:
            data = handler(flags)
        except ValueError as exc:
            return 0, json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False), ""
        return 0, json.dumps({"ok": True, "data": data}, ensure_ascii=False), ""

    def calls(self, cmd: str) -> list[list[str]]:
        return [c for c in self.commands if c[2] == cmd]

    def rows(self, table_id: str) -> list[dict]:
        return [dict(r["cells"], record_id=r["id"]) for r in self._table(table_id)["rows"]]

    # ---- 内部 ----
    @staticmethod
    def _parse(args: list[str]) -> dict:
        flags: dict = {}
        i = 0
        while i < len(args):
            if args[i][2:] in BOOL_FLAGS:
                flags[args[i][2:]] = True
                i += 1
            elif args[i].startswith("--") and i + 1 < len(args):
                key = args[i][2:]
                if key in ("record-id", "field-id"):
                    flags.setdefault(key, []).append(args[i + 1])
                else:
                    flags[key] = args[i + 1]
                i += 2
            else:
                i += 1
        return flags

    def _table(self, table_id: str) -> dict:
        return self.tables.setdefault(table_id, {"rows": [], "fields": []})

    def _add_fields(self, table: dict, cells: dict) -> None:
        for name in cells:
            if name not in table["fields"]:
                table["fields"].append(name)

    @staticmethod
    def _match(cell, op: str, value) -> bool:
        if op == "==":
            if isinstance(cell, list) and not isinstance(value, list):
                return value in cell
            return cell == value
        if op == "intersects":
            cells = cell if isinstance(cell, list) else [cell]
            wanted = value if isinstance(value, list) else [value]
            ids = lambda xs: {x["id"] if isinstance(x, dict) else x for x in xs if x is not None}
            return bool(ids(cells) & ids(wanted))
        raise ValueError(f"unsupported operator: {op}")

    def _filtered(self, table: dict, raw: str | None) -> list[dict]:
        rows = table["rows"]
        if not raw:
            return rows
        flt = json.loads(raw)
        combine = all if flt.get("logic", "and") == "and" else any
        return [r for r in rows if combine(
            self._match(r["cells"].get(f), op, v) for f, op, v in flt["conditions"])]

    def _matrix(self, table: dict, rows: list[dict], has_more: bool) -> dict:
        names = list(table["fields"])
        return {
            "data": [[r["cells"].get(n) for n in names] for r in rows],
            "fields": names,
            "field_id_list": [f"fld_{n}" for n in names],
            "record_id_list": [r["id"] for r in rows],
            "has_more": has_more,
        }

    def _list(self, flags: dict) -> dict:
        table = self._table(flags["table-id"])
        rows = self._filtered(table, flags.get("filter-json"))
        offset = int(flags.get("offset", 0))
        limit = int(flags.get("limit", 2000))
        if self.page_cap:
            limit = min(limit, self.page_cap)
        page = rows[offset:offset + limit]
        return self._matrix(table, page, offset + len(page) < len(rows))

    def _get(self, flags: dict) -> dict:
        table = self._table(flags["table-id"])
        wanted = set(flags.get("record-id", []))
        rows = [r for r in table["rows"] if r["id"] in wanted]
        return self._matrix(table, rows, False)

    @staticmethod
    def _body(flags: dict, key: str = "json"):
        raw = flags[key]
        if raw.startswith("@"):
            path = raw[1:]
            # 与真实 CLI 一致：只接受 cwd 下的相对路径
            if os.path.isabs(path) or path.startswith(("/", "\\")) or ":" in path or ".." in path.replace("\\", "/").split("/"):
                raise ValueError(f"unsafe file path: {path}")
            with open(path, encoding="utf-8") as f:
                raw = f.read()
        return json.loads(raw)

    def _create(self, flags: dict) -> dict:
        table = self._table(flags["table-id"])
        body = self._body(flags)
        self.bodies.append(("+record-batch-create", flags["table-id"], body))
        records = body["create_records"]
        if len(records) > MAX_BATCH:
            raise ValueError("batch exceeds 200")
        ids = []
        for cells in records:
            rid = f"rec{next(self._seq):06d}"
            table["rows"].append({"id": rid, "cells": dict(cells)})
            self._add_fields(table, cells)
            ids.append(rid)
        return {"record_id_list": ids}

    def _update(self, flags: dict) -> dict:
        table = self._table(flags["table-id"])
        body = self._body(flags)
        self.bodies.append(("+record-batch-update", flags["table-id"], body))
        updates = body["update_records"]
        if len(updates) > MAX_BATCH:
            raise ValueError("batch exceeds 200")
        by_id = {r["id"]: r for r in table["rows"]}
        for rid, cells in updates.items():
            if rid not in by_id:
                raise ValueError(f"record not found: {rid}")
            by_id[rid]["cells"].update(cells)
            self._add_fields(table, cells)
        return {"record_id_list": list(updates)}

    # ---- 表 / 字段 / 视图 ----
    def schema(self, name: str) -> dict[str, str]:
        return dict(self.tables[name]["schema"])

    def _named(self, flags: dict) -> dict:
        t = self.tables.get(flags["table-id"])
        if t is None or "schema" not in t:
            raise ValueError(f"table not found: {flags['table-id']}")
        return t

    def _add_schema_field(self, table: dict, spec: dict, flags: dict) -> None:
        name, ftype = spec.get("name"), spec.get("type")
        if not name or not ftype:
            raise ValueError("field needs name and type")
        if name in table["schema"]:
            raise ValueError(f"field exists: {name}")
        if ftype in GUIDE_TYPES and not flags.get("i-have-read-guide"):
            raise ValueError(f"{ftype} field requires --i-have-read-guide")
        if ftype == "link" and "schema" not in self.tables.get(spec.get("link_table"), {}):
            raise ValueError(f"link_table not found: {spec.get('link_table')}")
        if ftype == "formula" and not spec.get("expression"):
            raise ValueError("formula needs expression")
        if ftype == "lookup":
            if not all(k in spec for k in ("from", "select", "where")):
                raise ValueError("lookup needs from/select/where")
            if "schema" not in self.tables.get(spec["from"], {}):
                raise ValueError(f"lookup from not found: {spec['from']}")
        table["schema"][name] = ftype
        table["specs"][name] = spec

    def _table_list(self, flags: dict) -> dict:
        items = [{"id": n, "name": n, "records_count": 0} for n, t in self.tables.items() if "schema" in t]
        return {"tables": items, "total": len(items)}

    def _table_create(self, flags: dict) -> dict:
        name = flags["name"]
        if "schema" in self.tables.get(name, {}):
            raise ValueError(f"table exists: {name}")
        specs = self._body(flags, "fields")
        self.bodies.append(("+table-create", name, {"fields": specs}))
        table = self.tables.setdefault(name, {"rows": [], "fields": []})
        table.update(schema={}, specs={}, views={})
        for spec in specs:
            self._add_schema_field(table, spec, flags)
        return {"table": {"table_id": name, "table_name": name}}

    def _field_list(self, flags: dict) -> dict:
        t = self._named(flags)
        return {"fields": [{"id": f"fld_{n}", "name": n, "type": ty} for n, ty in t["schema"].items()],
                "total": len(t["schema"])}

    def _field_create(self, flags: dict) -> dict:
        t = self._named(flags)
        body = self._body(flags)
        self.bodies.append(("+field-create", flags["table-id"], body))
        specs = body if isinstance(body, list) else [body]
        for spec in specs:
            self._add_schema_field(t, spec, flags)
        return {"created": [s["name"] for s in specs]}

    def _view_list(self, flags: dict) -> dict:
        t = self._named(flags)
        return {"views": [{"id": v.get("id") or f"vew_{n}", "name": n, "type": v["type"]}
                          for n, v in t["views"].items()]}

    def _view_create(self, flags: dict) -> dict:
        t = self._named(flags)
        body = self._body(flags)
        self.bodies.append(("+view-create", flags["table-id"], body))
        if body["name"] in t["views"]:
            raise ValueError(f"view exists: {body['name']}")
        vid = f"vew_{body['name']}"
        t["views"][body["name"]] = {"id": vid, "type": body.get("type", "grid"),
                                    "filter": None, "group": None}
        return {"view": {"view_id": vid, "view_name": body["name"]}}

    def _view(self, flags: dict) -> dict:
        t = self._named(flags)
        raw = flags["view-id"]
        for v in t["views"].values():
            if v.get("id") == raw:
                return v
        if raw in t["views"]:
            raise ValueError(f"--view-id expects view id like vew_{raw}, got view name: {raw}")
        raise ValueError(f"view not found: {raw}")

    def _view_get_visible(self, flags: dict) -> dict:
        v = self._view(flags)
        return {"visible_fields": list(v.get("visible_fields") or self._named(flags)["schema"])}  # 未设置 = 全部列

    def _base_get(self, flags: dict) -> dict:
        token = flags["base-token"]
        return {"base": {"base_token": token, "name": "fake", "url": f"https://fake.feishu.cn/base/{token}"}}

    def _view_set_filter(self, flags: dict) -> dict:
        v = self._view(flags)
        v["filter"] = self._body(flags)
        self.bodies.append(("+view-set-filter", flags["table-id"], v["filter"]))
        return {}

    def _view_set_visible(self, flags: dict) -> dict:
        v = self._view(flags)
        v["visible_fields"] = self._body(flags)["visible_fields"]
        self.bodies.append(("+view-set-visible-fields", flags["table-id"], v["visible_fields"]))
        return {}

    def _view_set_group(self, flags: dict) -> dict:
        v = self._view(flags)
        v["group"] = self._body(flags)
        self.bodies.append(("+view-set-group", flags["table-id"], v["group"]))
        return {}

    # ---- workflow ----
    @staticmethod
    def _server_shape(defn: dict) -> dict:
        """模拟服务端对提交定义的改写：丢 client_token / next:null / btn_list:[]，补默认键。"""
        out = json.loads(json.dumps(defn))
        out.pop("client_token", None)
        for step in out.get("steps", []):
            if step.get("next") is None:
                step.pop("next", None)
            step["children"] = {"links": []}
            data = step.setdefault("data", {})
            if step.get("type", "").endswith("Trigger"):
                data["trigger_control_list"] = ["pasteUpdate", "automationBatchUpdate"]
            if step.get("type") == "LarkMessageAction":
                if not data.get("btn_list"):
                    data.pop("btn_list", None)
                data.update(button_config={}, content_type="text", title_template_color="blue")
        return out

    def put_workflow(self, defn: dict, status: str = "disabled") -> str:
        """测试辅助：直接放入一个线上 workflow（如客户自建的），返回 workflow_id。"""
        wid = f"wkf{next(self._seq):06d}"
        self.workflows[wid] = dict(self._server_shape(defn), workflow_id=wid, status=status,
                                   create_time="1", creator_id="ou_x", update_time="1", updater_id="ou_x")
        return wid

    def _wf(self, flags: dict) -> dict:
        wid = flags["workflow-id"]
        if wid not in self.workflows:
            raise ValueError(f"workflow not found: {wid}")
        return self.workflows[wid]

    def _wf_list(self, flags: dict) -> dict:
        items = [{"workflow_id": w["workflow_id"], "id": w["workflow_id"], "title": w["title"],
                  "status": w["status"], "create_time": "1", "creator_id": "ou_x", "update_time": "1"}
                 for w in self.workflows.values()]
        return {"items": items, "total": len(items)}

    def _wf_get(self, flags: dict) -> dict:
        return json.loads(json.dumps(self._wf(flags)))

    def _wf_create(self, flags: dict) -> dict:
        body = self._body(flags)
        self.bodies.append(("+workflow-create", "", body))
        if not body.get("client_token"):
            raise ValueError("client token is empty")
        wid = self.put_workflow(body, status="disabled")  # 新建后为 disabled
        return {self.create_id_key: wid}

    def _wf_update(self, flags: dict) -> dict:
        wf = self._wf(flags)
        body = self._body(flags)
        self.bodies.append(("+workflow-update", wf["workflow_id"], body))
        keep = {k: wf[k] for k in ("workflow_id", "status", "create_time", "creator_id")}
        wf.clear()
        wf.update(self._server_shape(body), update_time="2", updater_id="ou_x", **keep)  # 全量替换，不改启停
        return {"workflow_id": keep["workflow_id"]}

    def _wf_enable(self, flags: dict) -> dict:
        self._wf(flags)["status"] = "enabled"
        return {}

    def _wf_disable(self, flags: dict) -> dict:
        self._wf(flags)["status"] = "disabled"
        return {}
