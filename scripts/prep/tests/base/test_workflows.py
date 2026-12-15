import copy
import json
import re
import unittest
from pathlib import Path

from base.blueprint import load_blueprint
from base.runner import LarkRunner
from base.workflows import (apply_sync, load_templates, normalize, plan_sync, read_live,
                            render_workflow)
from tests.base.fake_lark import FakeLark

ROOT = Path(__file__).resolve().parents[4]
CONTRACT = json.loads((ROOT / "resources/config/base-contract.json").read_text(encoding="utf-8"))
DEPLOY = json.loads((ROOT / "resources/config/deploy.json").read_text(encoding="utf-8"))
PREFIX = CONTRACT["managed_prefix"]
BP = load_blueprint()
DROP = DEPLOY["server_added_defaults"]


def make_ids() -> dict:
    ids = {}
    for key, t in BP["tables"].items():
        ids[key] = t["name"]
        for f in t["fields"]:
            ids[f"{key}.{f['name']}"] = f"fld_{f['name']}"
    return ids


CONFIRM_URL = "https://x.feishu.cn/base/bas1?table=tbl_f&view=vew_confirm"
IDS = {**make_ids(), "view_url:fields.商品确认视图": CONFIRM_URL}


def expected_set() -> list[dict]:
    return [render_workflow(t, IDS) for t in load_templates()]


class Env:
    def __init__(self):
        self.fake = FakeLark()
        self.runner = LarkRunner(self.fake)
        self.logs: list[dict] = []

    def live(self):
        return read_live(self.runner, "bas1", PREFIX)

    def plan(self, expected=None):
        return plan_sync(expected or expected_set(), self.live(), PREFIX)

    def sync(self, expected=None):
        expected = expected or expected_set()
        actions = plan_sync(expected, self.live(), PREFIX)
        apply_sync(self.runner, "bas1", actions, expected, self.logs.append)
        return actions


class TemplateTests(unittest.TestCase):
    def test_four_templates_with_prefix(self):
        titles = [t["title"] for t in load_templates()]
        self.assertEqual(len(titles), 4)
        for title in titles:
            self.assertTrue(title.startswith(PREFIX + " "), title)

    def test_placeholders_resolve_against_blueprint(self):
        # 模板里的每个 {{field:表键.字段名}} / 触发器 field_name 都必须在蓝图里存在
        by_table = {t["name"]: {f["name"] for f in t["fields"]} for t in BP["tables"].values()}
        for tpl in load_templates():
            text = json.dumps(tpl, ensure_ascii=False)
            for key in re.findall(r"\{\{field:([^}]+)\}\}", text):
                self.assertIn(key, IDS, key)
            for key in re.findall(r"\{\{table:([^}]+)\}\}", text):
                self.assertIn(key, IDS, key)
            trigger = tpl["steps"][0]["data"]
            m = re.fullmatch(r"\{\{table:([^}]+)\}\}", trigger["table_name"])
            names = by_table[BP["tables"][m.group(1)]["name"] if m else trigger["table_name"]]
            for w in trigger.get("field_watch_info", []):
                self.assertIn(w["field_name"], names)
            if "watched_field_name" in trigger:
                self.assertIn(trigger["watched_field_name"], names)

    def test_view_url_placeholders_resolve_and_target_blueprint_views(self):
        views = {f"{v['table_key']}.{v['name']}" for v in BP["views"]}
        for tpl in load_templates():
            for key in re.findall(r"\{\{view_url:([^}]+)\}\}", json.dumps(tpl, ensure_ascii=False)):
                self.assertIn(key, views, key)

    def test_notification_button_opens_the_single_confirm_view(self):
        by_title = {t["title"]: t for t in expected_set()}
        self.assertNotIn(f"{PREFIX} 待确认通知", by_title)  # 已由「商品确认通知」取代
        self.assertNotIn(f"{PREFIX} 待补录通知", by_title)
        buttons = by_title[f"{PREFIX} 商品确认通知"]["steps"][1]["data"]["btn_list"]
        self.assertEqual(len(buttons), 1)  # 只留一个按钮：打开确认视图
        self.assertEqual(buttons[0]["btn_action"], "openLink")
        self.assertEqual(buttons[0]["link"], [{"value_type": "text", "value": CONFIRM_URL}])

    def test_init_notice_fires_on_new_deployment_record_and_shows_base_id(self):
        wf = {t["title"]: t for t in expected_set()}[f"{PREFIX} 初始化完成通知"]
        trig, notify = wf["steps"][0], wf["steps"][1]["data"]
        self.assertEqual(trig["type"], "AddRecordTrigger")
        self.assertEqual(trig["data"]["table_name"], BP["tables"]["deployment"]["name"])
        self.assertEqual(trig["data"]["watched_field_name"], "Base ID")
        self.assertEqual(notify["receiver"][0]["value"], "$.step_trigger.fld_操作员")
        content = notify["content"]
        self.assertIn({"value_type": "ref", "value": "$.step_trigger.fld_Base ID"}, content)
        self.assertIn("首次运行可忽略", "".join(c["value"] for c in content if c["value_type"] == "text"))
        self.assertEqual(notify["btn_list"][0]["link"][0]["value"], "$.step_trigger.recordLink")

    def test_formula_trigger_shape(self):
        by_title = {t["title"]: t for t in expected_set()}
        trig = by_title[f"{PREFIX} 商品确认通知"]["steps"][0]
        self.assertEqual(trig["type"], "SetRecordTrigger")
        self.assertEqual(trig["data"]["table_name"], BP["tables"]["products"]["name"])
        self.assertEqual(trig["data"]["field_watch_info"][0]["field_name"], "资料状态")
        self.assertNotIn("{{", json.dumps(by_title, ensure_ascii=False))

    def test_field_edit_sets_status_filled(self):
        wf = {t["title"]: t for t in expected_set()}[f"{PREFIX} 字段改值自动已填"]
        trig, act = wf["steps"][0], wf["steps"][1]
        self.assertEqual((trig["type"], act["type"]), ("SetRecordTrigger", "SetRecordAction"))
        self.assertEqual(trig["data"]["table_name"], BP["tables"]["fields"]["name"])
        self.assertEqual(trig["data"]["field_watch_info"], [{"field_name": "值"}])  # 不填 operator -> 任意修改
        self.assertEqual(act["data"]["ref_info"], {"step_id": "step_trigger"})
        self.assertEqual(act["data"]["field_values"],
                         [{"field_name": "状态", "value": [{"value_type": "option", "value": {"name": "已填"}}]}])

    def test_retired_templates_are_not_loaded(self):
        titles = {t["title"] for t in load_templates()}
        self.assertNotIn(f"{PREFIX} 待确认通知", titles)
        self.assertNotIn(f"{PREFIX} 待补录通知", titles)

    def test_unknown_placeholder_raises(self):
        with self.assertRaises(KeyError):
            render_workflow({"title": "x", "steps": [{"data": "{{field:products.不存在}}"}]}, IDS)
        with self.assertRaises(KeyError):
            render_workflow({"title": "x", "v": "{{table:nope}}"}, IDS)


class NormalizeTests(unittest.TestCase):
    def test_rules(self):
        a = {"client_token": "1", "title": "t", "steps": [
            {"id": "b", "next": None, "data": {"btn_list": [], "x": [], "y": "", "z": None, "keep": 0, "f": False,
                                               "button_config": {}}, "children": {"links": []}},
            {"id": "a", "next": "b", "data": {"trigger_control_list": ["pasteUpdate"]}}],
             "workflow_id": "w", "status": "enabled"}
        b = {"title": "t", "steps": [
            {"id": "a", "next": "b", "data": {}},
            {"id": "b", "data": {"keep": 0, "f": False}}]}
        self.assertEqual(normalize(a, DROP), normalize(b, DROP))
        self.assertEqual(normalize(a, DROP)["steps"][1]["data"], {"keep": 0, "f": False})

    def test_does_not_mutate_input(self):
        a = {"title": "t", "client_token": "1", "steps": [{"id": "b"}, {"id": "a"}]}
        snap = copy.deepcopy(a)
        normalize(a, DROP)
        self.assertEqual(a, snap)

    def test_option_value_id_is_ignored(self):
        """服务端会按名称给 option 补 id；模板只写 name，比较时抹掉 id 才算幂等。"""
        mine = {"title": "t", "steps": [{"id": "s", "data": {"field_values": [
            {"field_name": "状态", "value": [{"value_type": "option", "value": {"name": "已填"}}]}]}}]}
        server = copy.deepcopy(mine)
        server["steps"][0]["data"]["field_values"][0]["value"][0]["value"]["id"] = "optX"
        self.assertEqual(normalize(mine, DROP), normalize(server, DROP))


class SyncTests(unittest.TestCase):
    def test_create_when_missing(self):
        env = Env()
        actions = env.sync()
        self.assertEqual({a["op"] for a in actions}, {"create"})
        self.assertEqual(len(env.fake.workflows), 4)
        self.assertTrue(all(w["status"] == "enabled" for w in env.fake.workflows.values()))
        for _, _, body in [b for b in env.fake.bodies if b[0] == "+workflow-create"]:
            self.assertTrue(body["client_token"])

    def test_list_only_keys_do_not_break_noop(self):
        env = Env()
        env.sync()
        item = env.fake.workflows and env.runner.run(["base", "+workflow-list", "--base-token", "bas1"])["data"]["items"][0]
        self.assertIn("id", item)  # 列表项确实带了 get 定义里没有的键
        self.assertEqual({a["op"] for a in env.plan()}, {"noop"})

    def test_create_response_with_id_still_enabled(self):
        env = Env()
        env.fake.create_id_key = "id"
        env.sync()
        self.assertEqual(len(env.fake.workflows), 4)
        self.assertTrue(all(w["status"] == "enabled" for w in env.fake.workflows.values()))

    def test_missing_id_raises_clear_error(self):
        from base.runner import BaseError
        env = Env()
        env.fake.create_id_key = "other"
        with self.assertRaises(BaseError):
            env.sync()

    def test_second_sync_is_all_noop(self):
        env = Env()
        env.sync()
        self.assertEqual({a["op"] for a in env.plan()}, {"noop"})
        before = len(env.fake.commands)
        env.sync()
        self.assertEqual([c[2] for c in env.fake.commands[before:]
                          if c[2] in ("+workflow-create", "+workflow-update", "+workflow-enable")], [])

    def test_noop_when_identical_including_server_defaults(self):
        env = Env()
        for e in expected_set():
            env.fake.put_workflow(e, status="enabled")  # 服务端补了默认键、丢了 next:null
        self.assertEqual({a["op"] for a in env.plan()}, {"noop"})

    def test_update_when_steps_differ(self):
        env = Env()
        env.sync()
        wid, wf = next(iter(env.fake.workflows.items()))
        wf["steps"][1]["data"]["content"][0]["value"] = "被手改了"
        actions = env.sync()
        updates = [a for a in actions if a["op"] == "update"]
        self.assertEqual([a["workflow_id"] for a in updates], [wid])
        self.assertEqual(len(env.logs), 1)
        self.assertEqual(env.logs[0]["type"], "自动化覆盖")
        self.assertEqual(env.logs[0]["title"], wf["title"])
        self.assertRegex(env.logs[0]["old_digest"], r"^[0-9a-f]{12}$")
        self.assertEqual(len(env.fake.calls("+workflow-update")), 1)
        self.assertEqual({a["op"] for a in env.plan()}, {"noop"})
        self.assertEqual(env.fake.workflows[wid]["status"], "enabled")

    def test_disabled_managed_gets_enabled(self):
        env = Env()
        env.sync()
        wid = next(iter(env.fake.workflows))
        env.fake.workflows[wid]["status"] = "disabled"
        actions = env.sync()
        self.assertEqual([(a["op"], a["workflow_id"]) for a in actions if a["op"] != "noop"], [("enable", wid)])
        self.assertEqual(env.fake.workflows[wid]["status"], "enabled")
        self.assertEqual(env.logs, [])

    def test_update_of_disabled_also_enables(self):
        env = Env()
        env.sync()
        wid, wf = next(iter(env.fake.workflows.items()))
        wf["status"] = "disabled"
        wf["title"] = wf["title"]  # 标题不变
        wf["steps"][0]["title"] = "改了"
        env.sync()
        self.assertEqual(env.fake.workflows[wid]["status"], "enabled")
        self.assertEqual({a["op"] for a in env.plan()}, {"noop"})

    def test_customer_workflow_never_touched(self):
        env = Env()
        mine = [{"title": "订单提醒", "steps": [{"id": "s1", "type": "AddRecordTrigger", "data": {"table_name": "订单表"}}]},
                {"title": "待补录通知", "steps": [{"id": "s1", "type": "AddRecordTrigger", "data": {"table_name": "别的"}}]}]
        wids = [env.fake.put_workflow(d, status="disabled") for d in mine]
        snap = {w: copy.deepcopy(env.fake.workflows[w]) for w in wids}
        actions = env.sync()
        self.assertEqual({a["op"] for a in actions}, {"create"})
        self.assertFalse({a["title"] for a in actions} & {"订单提醒", "待补录通知"})
        self.assertFalse({a["workflow_id"] for a in actions} & set(wids))
        for c in env.fake.commands:
            if "--workflow-id" in c:  # update / enable / disable / get 都不得指向客户的 workflow
                self.assertNotIn(c[c.index("--workflow-id") + 1], wids)
        for w in wids:
            self.assertEqual(env.fake.workflows[w], snap[w])
        # 再同步一次仍然不碰
        self.assertEqual({a["op"] for a in env.plan()}, {"noop"})

    def test_never_deletes(self):
        env = Env()
        env.sync()
        extra = env.fake.put_workflow({"title": PREFIX + " 旧的托管流程", "steps": []})
        env.sync()
        self.assertIn(extra, env.fake.workflows)

    def test_retired_managed_workflow_is_disabled(self):
        """模板里撤销的托管项只停用，不删除；已停用的不重复下发。"""
        env = Env()
        env.sync()
        retired = env.fake.put_workflow({"title": PREFIX + " 待补录通知", "steps": []}, status="enabled")
        actions = env.plan()
        self.assertEqual([(a["op"], a["workflow_id"]) for a in actions if a["op"] != "noop"],
                         [("disable", retired)])
        env.sync()
        self.assertEqual(env.fake.workflows[retired]["status"], "disabled")
        self.assertEqual({a["op"] for a in env.plan()}, {"noop"})

    def test_expected_without_prefix_rejected(self):
        bad = [{"title": "待补录通知", "steps": []}]
        with self.assertRaises(ValueError):
            plan_sync(bad, [], PREFIX)


if __name__ == "__main__":
    unittest.main()
