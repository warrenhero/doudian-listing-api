"""Base 蓝图：对比线上结构，只增不改不删（建表 / 补字段 / 建视图）。

live 形如 {表名: {字段名: 类型}}；视图以保留键 "@view:<视图名>" 记入所属表（值为 "view"）。
"""
from __future__ import annotations

import copy
import json
from pathlib import Path

from .runner import LarkRunner, items

_ROOT = Path(__file__).resolve().parents[3]
BLUEPRINT_PATH = _ROOT / "resources/template/base-blueprint.json"
DEPLOY_PATH = _ROOT / "resources/config/deploy.json"
VIEW_PREFIX = "@view:"
_RANK = {"link": 1, "lookup": 2, "formula": 3}  # 依赖他表/他字段的类型，须在被依赖者之后创建
_NEEDS_GUIDE = ("formula", "lookup")  # lark-cli 要求带 --i-have-read-guide（guide 已按文档读过）


class SchemaConflict(ValueError):
    pass


def load_blueprint(path: Path | str | None = None, deploy: dict | None = None) -> dict:
    """读取蓝图；带 only_when 的字段仅在 deploy.json 对应取值匹配时保留（如 通知状态）。"""
    bp = json.loads(Path(path or BLUEPRINT_PATH).read_text(encoding="utf-8"))
    if deploy is None:
        deploy = json.loads(DEPLOY_PATH.read_text(encoding="utf-8"))
    for table in bp["tables"].values():
        table["fields"] = [f for f in table["fields"]
                           if all(deploy.get(k) == v for k, v in f.get("only_when", {}).items())]
    return bp


def _cli_field(field: dict, bp: dict) -> dict:
    """蓝图字段 -> lark-cli 字段 JSON（link_target_key 换成表名，去掉蓝图私有键）。"""
    out = {k: v for k, v in copy.deepcopy(field).items() if k not in ("link_target_key", "only_when")}
    if field["type"] == "link":
        out["link_table"] = bp["tables"][field["link_target_key"]]["name"]
    return out


def _view_op(bp: dict, view: dict) -> dict:
    spec = {k: copy.deepcopy(v) for k, v in view.items() if k != "table_key"}
    return {"op": "create_view", "table": bp["tables"][view["table_key"]]["name"], "view": spec}


def plan_schema_changes(blueprint: dict, live: dict[str, dict[str, str]]) -> list[dict]:
    """返回 create_table / create_field / create_view 列表；线上多出的表与字段忽略；同名异型抛 SchemaConflict。"""
    tables = [(t["name"], [_cli_field(f, blueprint) for f in t["fields"]]) for t in blueprint["tables"].values()]
    for name, fields in tables:
        for f in fields:
            have = live.get(name, {}).get(f["name"])
            if have is not None and have != f["type"]:
                raise SchemaConflict(f"{name}.{f['name']} 线上类型 {have}，蓝图要求 {f['type']}")

    create_tables, create_fields = [], []
    for name, fields in tables:
        if name not in live:
            create_tables.append({"op": "create_table", "table": name,
                                  "fields": [f for f in fields if f["type"] not in _RANK]})
            missing = [f for f in fields if f["type"] in _RANK]
        else:
            missing = [f for f in fields if f["name"] not in live[name]]
        create_fields += [{"op": "create_field", "table": name, "field": f} for f in missing]
    create_fields.sort(key=lambda o: _RANK.get(o["field"]["type"], 0))  # 稳定排序：普通 < link < lookup < formula

    views = [_view_op(blueprint, v) for v in blueprint.get("views", [])
             if VIEW_PREFIX + v["name"] not in live.get(blueprint["tables"][v["table_key"]]["name"], {})]
    return create_tables + create_fields + views


def _items(result: dict) -> list[dict]:
    return items(result)


def _name(item: dict, *keys: str) -> str:
    return next(item[k] for k in keys if k in item)


def read_live_schema(runner: LarkRunner, base_token: str) -> dict[str, dict[str, str]]:
    live: dict[str, dict[str, str]] = {}
    for t in _items(runner.run(["base", "+table-list", "--base-token", base_token])):
        name = _name(t, "table_name", "name")
        ref = t.get("table_id") or t.get("id") or name
        fields = _items(runner.run(["base", "+field-list", "--base-token", base_token, "--table-id", ref]))
        live[name] = {_name(f, "name", "field_name"): f["type"] for f in fields}
        views = _items(runner.run(["base", "+view-list", "--base-token", base_token, "--table-id", ref]))
        for v in views:
            live[name][VIEW_PREFIX + _name(v, "view_name", "name")] = "view"
    return live


def _dump(obj) -> str:
    return json.dumps(obj, ensure_ascii=False)


def apply_changes(runner: LarkRunner, base_token: str, changes: list[dict]) -> int:
    base = ["base"]
    for ch in changes:  # 先整体校验，避免执行到一半才发现非法操作
        if ch.get("op") not in ("create_table", "create_field", "create_view"):
            raise ValueError(f"不允许的操作: {ch.get('op')}")
    for ch in changes:
        table = ch["table"]
        if ch["op"] == "create_table":
            runner.run([*base, "+table-create", "--base-token", base_token, "--name", table,
                        "--fields", _dump(ch["fields"])])
        elif ch["op"] == "create_field":
            args = [*base, "+field-create", "--base-token", base_token, "--table-id", table,
                    "--json", _dump(ch["field"])]
            if ch["field"]["type"] in _NEEDS_GUIDE:
                args.append("--i-have-read-guide")
            runner.run(args)
        else:
            _create_view(runner, base_token, table, ch["view"])
    return len(changes)


def _view_id_from_result(result: dict) -> str | None:
    data = (result or {}).get("data")
    if not isinstance(data, dict):
        return None
    candidates = [data]
    for key in ("view", "data"):
        if isinstance(data.get(key), dict):
            candidates.insert(0, data[key])
    for obj in candidates:
        for key in ("view_id", "id"):
            value = obj.get(key)
            if isinstance(value, str) and value:
                return value
    return None


def _create_view(runner: LarkRunner, base_token: str, table: str, view: dict) -> None:
    def run(cmd: str, *extra: str) -> dict:
        return runner.run(["base", cmd, "--base-token", base_token, "--table-id", table, *extra])

    created = run("+view-create", "--json", _dump({"name": view["name"], "type": view.get("type", "grid")}))
    view_id = _view_id_from_result(created)
    if not view_id:
        views = _items(run("+view-list"))
        view_id = next((v.get("id") or v.get("view_id") for v in views
                        if (v.get("view_name") or v.get("name")) == view["name"]), None)
    if not view_id:
        raise ValueError(f"视图创建后未找到真实 view id: {table}/{view['name']}")
    if view.get("filter"):
        run("+view-set-filter", "--view-id", view_id, "--json", _dump(view["filter"]))
    if view.get("group"):
        run("+view-set-group", "--view-id", view_id, "--json", _dump(view["group"]))
    if view.get("visible_fields"):  # 只露出与核对相关的列，隐藏字段键/必填等无关列
        run("+view-set-visible-fields", "--view-id", view_id,
            "--json", _dump({"visible_fields": view["visible_fields"]}))


def get_base_url(runner: LarkRunner, base_token: str) -> str:
    return runner.run(["base", "+base-get", "--base-token", base_token])["data"]["base"]["url"].split("?")[0]


def sync_views(runner: LarkRunner, base_token: str, blueprint: dict,
               base_url: str | None = None) -> tuple[dict[str, str], list[str]]:
    """蓝图里的视图逐个校准：可见列与蓝图不一致（含早期建出来的全列视图）就改成蓝图的，一致则不写。

    只动蓝图里点名的视图；返回 ({"<表键>.<视图名>": 视图完整链接}, 本次改过可见列的视图)。
    """
    base_url = base_url or get_base_url(runner, base_token)
    table_ids = {_name(t, "table_name", "name"): t.get("id") or t.get("table_id")
                 for t in _items(runner.run(["base", "+table-list", "--base-token", base_token]))}
    links, updated, listed = {}, [], {}
    for view in blueprint.get("views", []):
        key = view["table_key"]
        table = blueprint["tables"][key]["name"]
        if table not in listed:
            listed[table] = {_name(v, "view_name", "name"): v.get("id") or v.get("view_id")
                             for v in _items(runner.run(["base", "+view-list", "--base-token", base_token,
                                                         "--table-id", table]))}
        vid = listed[table].get(view["name"])
        if not vid:
            raise ValueError(f"视图不存在，无法生成链接: {table}/{view['name']}")
        want = view.get("visible_fields")
        if want:
            got = runner.run(["base", "+view-get-visible-fields", "--base-token", base_token,
                              "--table-id", table, "--view-id", vid])["data"]["visible_fields"]
            if set(got) != set(want):
                runner.run(["base", "+view-set-visible-fields", "--base-token", base_token, "--table-id", table,
                            "--view-id", vid, "--json", _dump({"visible_fields": want})])
                updated.append(f"{key}.{view['name']}")
        links[f"{key}.{view['name']}"] = f"{base_url}?table={table_ids.get(table, table)}&view={vid}"
    return links, updated
