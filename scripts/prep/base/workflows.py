"""托管 workflow：渲染模板 -> 规范化比较 -> 同步（只增改启，绝不删除；撤销的托管项只停用，绝不碰无前缀的 workflow）。

deploy.json 的 workflow_mode == "ops-script" 时，Skill 路径不调用 apply_sync，
只输出 plan_sync 的动作清单交给运营脚本（Task 11 处理）。
"""
from __future__ import annotations

import hashlib
import json
import re
import uuid
from pathlib import Path
from typing import Any, Callable

from .runner import BaseError, LarkRunner, items

_ROOT = Path(__file__).resolve().parents[3]
TEMPLATE_DIR = _ROOT / "resources/template/workflows"
DEPLOY_PATH = _ROOT / "resources/config/deploy.json"
_PLACEHOLDER = re.compile(r"\{\{(field|table|view_url):([^}]+)\}\}")


def load_templates(directory: Path | str | None = None) -> list[dict]:
    """只加载正式模板；`_` 开头的文件是从线上撤销的旧模板，留档但不加载。"""
    paths = sorted(Path(directory or TEMPLATE_DIR).glob("*.json"))
    return [json.loads(p.read_text(encoding="utf-8")) for p in paths if not p.name.startswith("_")]


def render_workflow(template: dict, ids: dict[str, str]) -> dict:
    """{{field:<表键>.<字段名>}} -> ids["<表键>.<字段名>"]（fieldId）；{{table:<表键>}} -> ids["<表键>"]（表名）；
    {{view_url:<表键>.<视图名>}} -> ids["view_url:<表键>.<视图名>"]（该视图的完整链接）。"""
    def sub(m: re.Match) -> str:
        key = f"view_url:{m.group(2)}" if m.group(1) == "view_url" else m.group(2)
        return ids[key]  # 未知占位符 -> KeyError

    def walk(v: Any) -> Any:
        if isinstance(v, str):
            return _PLACEHOLDER.sub(sub, v)
        if isinstance(v, list):
            return [walk(x) for x in v]
        if isinstance(v, dict):
            return {k: walk(x) for k, x in v.items()}
        return v

    return walk(template)


def _empty(v: Any) -> bool:
    return v is None or v == "" or v == [] or v == {}


def normalize(defn: dict, drop_keys: list[str]) -> dict:
    """抹平服务端改写：去 client_token / drop_keys / 空值（含 next:null、btn_list:[]），
    option 值里的 id（服务端按名称反查后补的，模板不写），steps 按 id 排序。"""
    drop = set(drop_keys) | {"client_token"}

    def clean(v: Any) -> Any:
        if isinstance(v, dict):
            is_option = v.get("value_type") == "option"
            out = {}
            for k, x in v.items():
                if k in drop:
                    continue
                if is_option and k == "value" and isinstance(x, dict):  # {"name": "已填"} <- {"id": "opt..", "name": ..}
                    x = {kk: vv for kk, vv in x.items() if kk != "id"}
                x = clean(x)
                if not _empty(x):
                    out[k] = x
            return out
        if isinstance(v, list):
            return [clean(x) for x in v]
        return v

    out = clean(defn)
    if isinstance(out.get("steps"), list):
        out["steps"] = sorted(out["steps"], key=lambda s: str(s.get("id", "")))
    return out


def _drop_keys() -> list[str]:
    return json.loads(DEPLOY_PATH.read_text(encoding="utf-8"))["server_added_defaults"]


def _digest(norm: dict) -> str:
    raw = json.dumps(norm, ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:12]


def _dump(obj) -> str:
    return json.dumps(obj, ensure_ascii=False)


def _wid(d: dict, what: str) -> str:
    """从列表项 / get / create 的响应里取 workflow id（兼容 workflow_id 与 id）。"""
    wid = d.get("workflow_id") or d.get("id")
    if not wid:
        raise BaseError(f"{what} 响应缺少 workflow_id/id: {_dump(d)[:200]}")
    return wid


def read_live(runner: LarkRunner, base_token: str, prefix: str) -> list[dict]:
    """列出线上 workflow；仅带前缀的才 +workflow-get，定义只取 get 结果，id 与 status 取自列表项。"""
    live = []
    for item in items(runner.run(["base", "+workflow-list", "--base-token", base_token])):
        wid = _wid(item, "+workflow-list")
        if str(item.get("title", "")).startswith(prefix):
            got = runner.run(["base", "+workflow-get", "--base-token", base_token, "--workflow-id", wid])["data"]
            live.append({**got, "workflow_id": wid, "status": item.get("status", got.get("status"))})
        else:  # 客户的 workflow：只保留列表字段，不读不碰
            live.append({**item, "workflow_id": wid})
    return live


def plan_sync(expected: list[dict], live: list[dict], prefix: str,
              drop_keys: list[str] | None = None) -> list[dict]:
    """每个期望 workflow 产出一个动作：create / update / enable / noop。

    线上以托管前缀命名、但已不在模板里的项，产出一个 disable（撤销的托管项只停用，不删除）；
    无前缀的线上项一律忽略。
    """
    drop = _drop_keys() if drop_keys is None else drop_keys
    managed = {}
    for w in live:
        if str(w.get("title", "")).startswith(prefix):
            managed.setdefault(w["title"], w)
    actions = []
    for exp in expected:
        title = exp.get("title", "")
        if not title.startswith(prefix):
            raise ValueError(f"托管 workflow 标题必须以 {prefix} 开头: {title!r}")
        cur = managed.get(title)
        if cur is None:
            actions.append({"op": "create", "title": title, "workflow_id": None})
            continue
        disabled = cur.get("status") == "disabled"
        old = normalize(cur, drop)
        if old != normalize(exp, drop):
            actions.append({"op": "update", "title": title, "workflow_id": cur["workflow_id"],
                            "old_digest": _digest(old), "then_enable": disabled})
        elif disabled:
            actions.append({"op": "enable", "title": title, "workflow_id": cur["workflow_id"]})
        else:
            actions.append({"op": "noop", "title": title, "workflow_id": cur["workflow_id"]})
    wanted = {e.get("title", "") for e in expected}
    for title, cur in managed.items():
        if title not in wanted and cur.get("status") != "disabled":
            actions.append({"op": "disable", "title": title, "workflow_id": cur["workflow_id"]})
    return actions


def apply_sync(runner: LarkRunner, base_token: str, actions: list[dict], expected: list[dict],
               log: Callable[[dict], None]) -> None:
    """执行 plan_sync 的动作。新建的 workflow 默认 disabled，创建后立即启用；update 前先记覆盖日志。"""
    by_title = {e["title"]: e for e in expected}
    base = ["base"]

    def body(title: str) -> str:
        return _dump({**by_title[title], "client_token": uuid.uuid4().hex})

    def enable(wid: str) -> None:
        runner.run([*base, "+workflow-enable", "--base-token", base_token, "--workflow-id", wid])

    for act in actions:
        op, title = act["op"], act["title"]
        if op == "noop":
            continue
        if op == "create":
            res = runner.run([*base, "+workflow-create", "--base-token", base_token, "--json", body(title)])
            enable(_wid(res["data"], "+workflow-create"))
        elif op == "update":
            log({"type": "自动化覆盖", "title": title, "old_digest": act.get("old_digest")})
            runner.run([*base, "+workflow-update", "--base-token", base_token,
                        "--workflow-id", act["workflow_id"], "--json", body(title)])
            if act.get("then_enable"):
                enable(act["workflow_id"])
        elif op == "enable":
            enable(act["workflow_id"])
        elif op == "disable":
            runner.run([*base, "+workflow-disable", "--base-token", base_token,
                        "--workflow-id", act["workflow_id"]])
        else:
            raise ValueError(f"不允许的操作: {op}")
