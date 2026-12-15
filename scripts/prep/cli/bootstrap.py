"""初始化 / 校准 Base：python scripts/cli/bootstrap.py [--base-token T] [--style-code C --folder F]

模式：
- 带 --style-code/--folder：为这一款确保一个独立 Base（复用 > 按标题接管 > 从模板复制 > 逐表创建），
  然后校准表/视图/自动化，并写「部署信息」。模板 Base 只含结构、不含商品数据。
- 不带 --style-code：保持 1.1.1 旧行为（唯一 Base），仅供兼容与旧测试。

输出 {"base_token","tables","schema_changes","workflow_actions",...}。
"""
from __future__ import annotations

import argparse
import datetime
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from base.blueprint import (apply_changes, get_base_url, load_blueprint,  # noqa: E402
                            plan_schema_changes, read_live_schema, sync_views)
from base.runner import BaseError, LarkRunner, _subprocess_exec, items  # noqa: E402
from base.workflows import apply_sync, load_templates, plan_sync, read_live, render_workflow  # noqa: E402
from cli._common import (BASE_TITLE, CONTRACT, TEMPLATE_TITLE, CliError, current_open_id,  # noqa: E402
                         find_token, load_config, make_store, read_binding, run, title_matches,
                         write_binding)

CORE_TABLES = ("部署信息", "商品资料", "款字段表")


def _is_user(out: str) -> bool:
    try:
        info = json.loads(out)
    except ValueError:
        return False
    if not isinstance(info, dict) or info.get("ok") is False:
        return False
    return info.get("identity") == "user" or bool((info.get("identities") or {}).get("user"))


def check_auth(exec) -> None:
    """先试 auth status；新版 lark-cli 已移除该子命令，则用一次真实的用户身份只读调用核验。"""
    code, out, err = exec(["lark-cli", "auth", "status", "--json"])
    if code == 0 and _is_user(out):
        return
    code2, out2, err2 = exec(["lark-cli", "api", "GET", "authen/v1/user_info", "--as", "user"])
    if code2 == 0 and _is_user(out2):
        return
    raise CliError(f"lark-cli 未以用户身份授权，请先运行 lark-cli auth login: {(err2 or err or out2 or out).strip()[:200]}")


def base_alive(runner: LarkRunner, token: str) -> bool:
    try:
        runner.run(["base", "+base-get", "--base-token", token])
        return True
    except BaseError:
        return False


def _create_base(runner: LarkRunner, bp: dict, title: str) -> str:
    first = plan_schema_changes(bp, {})[0]
    data = runner.run(["base", "+base-create", "--name", title, "--table-name", first["table"],
                       "--fields", json.dumps(first["fields"], ensure_ascii=False)])["data"]
    token = find_token(data)
    if not token:
        raise CliError("新建 Base 未返回 base_token")
    return token


def find_or_create_base(runner: LarkRunner, bp: dict, warnings: list[str],
                        title: str = BASE_TITLE) -> tuple[str, bool]:
    """按标题找；没有就建。返回 (token, 是否新建)。"""
    exact = title_matches(runner, title, warnings)
    if len(exact) > 1:
        raise CliError(f"找到多个标题为「{title}」的 Base，请用 --base-token 指定")
    if exact:
        return find_token(exact[0]), False
    return _create_base(runner, bp, title), True


def copy_base(runner: LarkRunner, template_token: str, name: str) -> str:
    """从模板复制结构（不带记录）。"""
    data = runner.run(["base", "+base-copy", "--base-token", template_token,
                       "--without-content", "--name", name])["data"]
    token = find_token(data)
    if not token:
        raise CliError("复制 Base 未返回 base_token")
    return token


def field_ids(runner: LarkRunner, token: str, bp: dict) -> dict[str, str]:
    """workflow 模板占位符：{{table:k}} -> 表名，{{field:k.字段名}} -> 字段 id。"""
    ids = {}
    for key, table in bp["tables"].items():
        ids[key] = table["name"]
        listed = runner.run(["base", "+field-list", "--base-token", token, "--table-id", table["name"]])
        for f in items(listed):
            ids[f"{key}.{f.get('name') or f.get('field_name')}"] = f.get("id") or f.get("field_id")
    return ids


def record_deployment(token: str, base_url: str, exec, operator: str | None, workflow_mode: str,
                      warnings: list[str]) -> dict:
    """把 Base ID 记进「部署信息」表。须在所有自动化启用之后调用：新增记录才会触发初始化完成通知。"""
    try:
        operator = operator or current_open_id(exec)
    except CliError as exc:
        operator = None
        warnings.append(f"取不到当前登录用户，「部署信息」里没填操作员，不会收到通知：{exc}。Base ID：{token}")
    stamp = datetime.datetime.now().astimezone().isoformat(timespec="seconds")
    recorded = make_store(token, exec).record_deployment(base_url, operator, stamp)
    return {"recorded": recorded, "operator": operator,
            "notified_by": "workflow" if recorded and operator and workflow_mode == "skill" else None}


def calibrate(runner: LarkRunner, token: str, bp: dict, deploy: dict, exec,
              operator: str | None, warnings: list[str], record: bool = True) -> dict:
    """对比线上结构，只增不改不删；校准视图；同步托管自动化；可选写部署信息。"""
    base_url = get_base_url(runner, token)
    changes = plan_schema_changes(bp, read_live_schema(runner, token))
    apply_changes(runner, token, changes)

    prefix = CONTRACT["managed_prefix"]
    view_links, columns_updated = sync_views(runner, token, bp, base_url)
    ids = {**field_ids(runner, token, bp), **{f"view_url:{k}": v for k, v in view_links.items()}}
    expected = [render_workflow(t, ids) for t in load_templates()]
    actions = plan_sync(expected, read_live(runner, token, prefix), prefix, deploy["server_added_defaults"])
    if deploy["workflow_mode"] == "skill":
        apply_sync(runner, token, actions, expected, log=make_store(token, exec).add_log)
    if record:
        deployment = record_deployment(token, base_url, exec, operator, deploy["workflow_mode"], warnings)
    else:
        deployment = {"recorded": False, "operator": None, "notified_by": None}
    return {"base_url": base_url, "schema_changes": len(changes),
            "schema_ops": [f"{c['op']} {c['table']} {c.get('field', c.get('view', {})).get('name', '')}".strip()
                           for c in changes],
            "view_links": view_links, "view_columns_updated": columns_updated,
            "deployment": deployment, "workflow_mode": deploy["workflow_mode"],
            "workflow_actions": actions}


def ensure_template(runner: LarkRunner, bp: dict, deploy: dict, exec,
                    warnings: list[str]) -> str:
    """模板 Base：已绑定且可访问就复用；否则查找/新建并校准一次。"""
    bound = (read_binding().get("template_base") or {}).get("base_token")
    if bound and base_alive(runner, bound):
        return bound
    token, _ = find_or_create_base(runner, bp, warnings, title=TEMPLATE_TITLE)
    calibrate(runner, token, bp, deploy, exec, None, warnings, record=False)
    write_binding(template_base={"base_token": token, "base_url": get_base_url(runner, token)})
    return token


def _has_core_tables(runner: LarkRunner, token: str) -> bool:
    try:
        live = read_live_schema(runner, token)
    except BaseError:
        return False
    return all(name in live for name in CORE_TABLES)


def adopt_or_copy(runner: LarkRunner, bp: dict, deploy: dict, exec, style_code: str, key: str,
                  warnings: list[str]) -> tuple[str, str]:
    """先按标题接管同款 Base；没有就用模板复制；复制失败再逐表创建。"""
    for title in dict.fromkeys((style_code, key)):
        matches = title_matches(runner, title, warnings)
        if not matches:
            continue
        if len(matches) > 1:
            raise CliError(f"找到多个标题为「{title}」的 Base，请先处理重名")
        token = find_token(matches[0])
        if not _has_core_tables(runner, token):
            raise CliError(f"标题为「{title}」的 Base 不是本技能的结构（缺核心表），不会覆盖它")
        return token, "adopted"
    _warn_possible_duplicate(style_code, warnings)
    template = ensure_template(runner, bp, deploy, exec, warnings)
    try:
        return copy_base(runner, template, style_code), "template-copy"
    except BaseError as exc:
        warnings.append(f"模板复制失败，改为逐表创建：{exc}")
        token, _ = find_or_create_base(runner, bp, warnings, title=style_code)
        return token, "schema-create"


def _warn_possible_duplicate(style_code: str, warnings: list[str]) -> None:
    """新建前提醒：旧表里可能已有同款（改过名 / 缺搜索权限时按标题查不到）。绝不自动删除旧表。"""
    if not read_binding().get("base_token") and not any("search:docs" in w for w in warnings):
        return
    warnings.append(
        f"没找到标题为「{style_code}」的 Base，将新建一张；旧表原样保留，不迁移、不删除。"
        f"如果之前手工建过同款表（改过名或当前查不到），先到飞书搜索「{style_code}」确认，"
        f"避免两套数据并存；确认是它就把标题改成「{style_code}」再重跑，会自动接管。")


def ensure_product_base(runner: LarkRunner, bp: dict, deploy: dict, exec, style_code: str,
                        folder: str | None, warnings: list[str],
                        operator: str | None = None) -> tuple[str, str, str, dict]:
    """确保这一款的独立 Base；返回 (token, key, source, calibrate_result)。"""
    key = Path(folder).name if folder else style_code
    binding = read_binding()
    entry = (binding.get("bases") or {}).get(key)
    token = entry.get("base_token") if isinstance(entry, dict) else entry
    source = "existing"
    if not (token and base_alive(runner, token)):
        token, source = adopt_or_copy(runner, bp, deploy, exec, style_code, key, warnings)
        bases = dict(binding.get("bases") or {})
        bases[key] = {"style_code": style_code, "base_token": token,
                      "base_url": get_base_url(runner, token)}
        write_binding(bases=bases)
    write_binding(active={"folder": key, "style_code": style_code})
    result = calibrate(runner, token, bp, deploy, exec, operator, warnings, record=True)
    return token, key, source, result


def bootstrap(args, exec, deploy) -> dict:
    exec = exec or _subprocess_exec
    check_auth(exec)
    runner = LarkRunner(exec)
    deploy = deploy or load_config("deploy.json")
    bp = load_blueprint(deploy=deploy)
    warnings: list[str] = []

    if args.style_code:
        token, key, source, result = ensure_product_base(
            runner, bp, deploy, exec, args.style_code, args.folder, warnings, args.operator)
        return {"base_token": token, "style_code": args.style_code, "folder": args.folder,
                "base_key": key, "source": source, "tables": CONTRACT["tables"],
                "warnings": warnings, **result}

    bound = read_binding().get("base_token")
    token = (args.base_token or (bound if bound and base_alive(runner, bound) else None)
             or find_or_create_base(runner, bp, warnings)[0])
    base_url = get_base_url(runner, token)
    write_binding(base_token=token, base_url=base_url, title=BASE_TITLE)

    result = calibrate(runner, token, bp, deploy, exec, args.operator, warnings, record=True)
    return {"base_token": token, "tables": CONTRACT["tables"], "warnings": warnings, **result}


def main(argv: list[str] | None = None, exec=None, deploy: dict | None = None) -> int:
    p = argparse.ArgumentParser(description="初始化 / 校准 Base")
    p.add_argument("--base-token", help="已有 Base；不给则先用本机记住的，再按标题查找，找不到才新建")
    p.add_argument("--style-code", help="为这一款确保独立 Base（款式编码）")
    p.add_argument("--folder", help="款目录；与 --style-code 一起用，binding 按目录名索引")
    p.add_argument("--operator", help="初始化完成通知的接收人 open_id；可省：默认当前登录的飞书用户")
    args = p.parse_args(argv)
    if args.folder and not args.style_code:
        p.error("--folder 需要同时给 --style-code")
    return run(lambda: bootstrap(args, exec, deploy))


if __name__ == "__main__":
    sys.exit(main())
