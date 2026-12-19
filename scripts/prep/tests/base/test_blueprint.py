import copy
import json
import unittest
from pathlib import Path

from base.blueprint import (SchemaConflict, apply_changes, load_blueprint, plan_schema_changes,
                            read_live_schema)
from base.runner import BaseError, LarkRunner
from tests.base.fake_lark import FakeLark

ROOT = Path(__file__).resolve().parents[4]
CONTRACT = json.loads((ROOT / "resources/config/base-contract.json").read_text(encoding="utf-8"))
LAB = json.loads((ROOT / "references/draft/lab-base-schema.json").read_text(encoding="utf-8"))
ALLOWED = {"create_table", "create_field", "create_view"}
BP = load_blueprint()


def full_live(bp=BP) -> dict:
    live = {}
    for t in bp["tables"].values():
        live[t["name"]] = {f["name"]: f["type"] for f in t["fields"]}
    for v in bp.get("views", []):
        live[bp["tables"][v["table_key"]]["name"]]["@view:" + v["name"]] = "view"
    return live


def tname(key):
    return BP["tables"][key]["name"]


def fnames(key):
    return {f["name"] for f in BP["tables"][key]["fields"]}


class PlanTest(unittest.TestCase):
    def test_empty_live_creates_everything(self):
        ops = plan_schema_changes(BP, {})
        created = [o["table"] for o in ops if o["op"] == "create_table"]
        self.assertEqual(sorted(created), sorted(t["name"] for t in BP["tables"].values()))
        self.assertEqual(len(created), len(BP["tables"]))
        self.assertTrue({o["op"] for o in ops} <= ALLOWED)

    def test_complete_live_yields_no_changes(self):
        self.assertEqual(plan_schema_changes(BP, full_live()), [])

    def test_deployment_table_is_first_tab_with_plain_fields(self):
        ops = plan_schema_changes(BP, {})
        self.assertEqual(ops[0]["table"], tname("deployment"))  # 新建 Base 的第一个标签页，打开就能看到 Base ID
        self.assertEqual([f["name"] for f in ops[0]["fields"]],
                         ["Base ID", "Base链接", "操作员", "提示词写法", "记录时间"])
        self.assertEqual(BP["tables"]["deployment"]["name"], CONTRACT["tables"]["deployment"])

    def test_missing_field_only(self):
        live = full_live()
        del live[tname("products")]["草稿ID"]
        ops = plan_schema_changes(BP, live)
        self.assertEqual(len(ops), 1)
        self.assertEqual((ops[0]["op"], ops[0]["table"], ops[0]["field"]["name"]),
                         ("create_field", tname("products"), "草稿ID"))

    def test_missing_view_only(self):
        live = full_live()
        del live[tname("fields")]["@view:商品确认视图"]
        ops = plan_schema_changes(BP, live)
        self.assertEqual([(o["op"], o["table"], o["view"]["name"]) for o in ops],
                         [("create_view", tname("fields"), "商品确认视图")])

    def test_extra_live_field_ignored(self):
        live = full_live()
        live[tname("products")]["客户自建字段"] = "text"
        live["客户自建表"] = {"随便": "number"}
        self.assertEqual(plan_schema_changes(BP, live), [])

    def test_type_conflict_raises(self):
        live = full_live()
        live[tname("products")]["草稿ID"] = "number"
        with self.assertRaises(SchemaConflict):
            plan_schema_changes(BP, live)

    def test_never_emits_delete(self):
        cases = [{}, full_live()]
        for key in BP["tables"]:
            live = full_live()
            live[tname(key)] = {}
            cases.append(live)
            live2 = full_live()
            live2.pop(tname(key))
            cases.append(live2)
        for live in cases:
            for op in plan_schema_changes(BP, live):
                self.assertIn(op["op"], ALLOWED)

    def test_blueprint_keeps_existing_tables(self):
        for key, table in LAB["tables"].items():
            self.assertIn(key, BP["tables"])
            self.assertEqual(BP["tables"][key]["name"], table["name"])
            mine = {f["name"]: f for f in BP["tables"][key]["fields"]}
            for f in table["fields"]:
                self.assertEqual(mine[f["name"]], f, f"{key}.{f['name']} 被改动")

    def test_no_duplicate_field_names(self):
        for key, t in BP["tables"].items():
            names = [f["name"] for f in t["fields"]]
            self.assertEqual(len(names), len(set(names)), key)

    def test_depended_fields_ordered_after_their_targets(self):
        ops = plan_schema_changes(BP, {})
        order = [o["field"]["type"] for o in ops if o["op"] == "create_field"]
        self.assertLess(order.index("link"), order.index("formula"))
        self.assertEqual(order[-1], "formula")
        self.assertEqual([o["op"] for o in ops][-1], "create_view")
        # create_table 只带不依赖他表的字段
        for o in ops:
            if o["op"] == "create_table":
                self.assertTrue(all(f["type"] not in ("link", "lookup", "formula") for f in o["fields"]))
                self.assertNotIn("link_target_key", json.dumps(o))

    def test_link_uses_table_name(self):
        ops = plan_schema_changes(BP, {})
        links = [o["field"] for o in ops if o["op"] == "create_field" and o["field"]["type"] == "link"]
        batch_link = next(f for f in links if f["name"] == "批次")
        self.assertEqual(batch_link["link_table"], tname("batches"))


class ContractCoverageTest(unittest.TestCase):
    def test_contract_fields_present(self):
        self.assertLessEqual(set(CONTRACT["products_fields"]), fnames("products"))
        self.assertEqual(set(CONTRACT["field_row_fields"]), fnames("fields"))
        self.assertEqual(BP["tables"]["fields"]["name"], CONTRACT["tables"]["fields"])
        self.assertEqual(BP["tables"]["batches"]["name"], CONTRACT["tables"]["batches"])

    def test_fields_used_by_store_exist(self):
        self.assertLessEqual({"批次号", "目标店铺", "执行运营"}, fnames("batches"))
        self.assertLessEqual({"款式键", "商品名称", "类目", "批次", "收集完成", "已确认", "缺项数", "待确认数",
                              "资料状态", "草稿状态", "草稿ID", "主图来源", "阻塞原因", "字段差异摘要", "耗时秒",
                              "执行运营"},
                             fnames("products"))
        self.assertLessEqual({"商品编码", "关联商品", "颜色", "尺码"}, fnames("sku_images"))
        self.assertLessEqual({"素材键", "图片用途", "来源证据", "内容SHA256", "关联商品", "宽度", "高度"},
                             fnames("assets"))
        self.assertLessEqual({"流水键", "技术证据", "关联商品"}, fnames("runs"))

    def test_field_types(self):
        by = {f["name"]: f for f in BP["tables"]["fields"]["fields"]}
        self.assertEqual(by["款"]["type"], "link")
        self.assertEqual(by["款"]["link_target_key"], "products")
        self.assertEqual([o["name"] for o in by["来源"]["options"]], CONTRACT["sources"])
        self.assertEqual([o["name"] for o in by["状态"]["options"]], CONTRACT["field_status"])
        self.assertEqual(by["字段键"]["type"], "text")  # 主字段须为文本
        p = {f["name"]: f for f in BP["tables"]["products"]["fields"]}
        self.assertEqual(p["资料状态"]["type"], "formula")
        for state in CONTRACT["states"]["资料状态"]:
            self.assertIn(state, p["资料状态"]["expression"])
        self.assertEqual(p["缺项数"]["type"], "number")  # lookup 在自动化消息里取不到值
        self.assertEqual(p["待确认数"]["type"], "number")
        self.assertEqual(p["执行运营"]["type"], "user")  # 消息接收人必须是人员字段
        self.assertEqual([o["name"] for o in p["草稿状态"]["options"]], CONTRACT["states"]["草稿状态"])
        self.assertEqual(BP["tables"]["batches"]["fields"][2]["type"], "user")

    def test_notify_field_follows_deploy(self):
        self.assertNotIn("通知状态", fnames("products"))  # deploy.json: notify_trigger = formula
        bp = load_blueprint(deploy={"notify_trigger": "select-field"})
        self.assertIn("通知状态", {f["name"] for f in bp["tables"]["products"]["fields"]})

    def test_view_definition(self):
        views = BP["views"]
        self.assertEqual(len(views), 1)  # 只有一种确认视图，取代原「补录」「待确认」两个
        v = views[0]
        self.assertEqual((v["table_key"], v["name"]), ("fields", "商品确认视图"))
        self.assertNotIn("filter", v)  # 全部字段一次看完，缺失项表现为状态=缺失
        self.assertNotIn("字段键", v["visible_fields"])
        self.assertNotIn("必填", v["visible_fields"])
        self.assertIn("证据", v["visible_fields"])
        self.assertEqual(v["group"]["group_config"][0]["field"], "款")


def make():
    fake = FakeLark()
    return fake, LarkRunner(exec=fake)


class ApplyTest(unittest.TestCase):
    def test_apply_from_empty_then_idempotent(self):
        fake, runner = make()
        ops = plan_schema_changes(BP, read_live_schema(runner, "bas"))
        n = apply_changes(runner, "bas", ops)
        self.assertEqual(n, len(ops))
        live = read_live_schema(runner, "bas")
        self.assertEqual(plan_schema_changes(BP, live), [])
        self.assertEqual(apply_changes(runner, "bas", []), 0)
        for t in BP["tables"].values():
            self.assertEqual(set(live[t["name"]]) - {"@view:商品确认视图"}, {f["name"] for f in t["fields"]})

    def test_formula_and_lookup_pass_read_guide_flag(self):
        fake, runner = make()
        apply_changes(runner, "bas", plan_schema_changes(BP, {}))
        creates = fake.calls("+field-create")
        guided = [c for c in creates if "--i-have-read-guide" in c]
        self.assertEqual(len(guided), 1)  # 资料状态（公式字段；假 CLI 缺此标志会直接失败）

    def test_table_create_json_goes_via_file(self):
        fake, runner = make()
        apply_changes(runner, "bas", plan_schema_changes(BP, {}))
        for c in fake.calls("+table-create"):
            self.assertTrue(c[c.index("--fields") + 1].startswith("@"))

    def test_no_destructive_commands(self):
        fake, runner = make()
        apply_changes(runner, "bas", plan_schema_changes(BP, {}))
        apply_changes(runner, "bas", plan_schema_changes(BP, read_live_schema(runner, "bas")))
        for c in fake.commands:
            self.assertNotIn("delete", c[2])
            self.assertNotIn("update", c[2])

    def test_customer_field_survives_and_missing_filled(self):
        fake, runner = make()
        apply_changes(runner, "bas", plan_schema_changes(BP, {}))
        # 客户自建字段；并模拟线上缺一个字段
        runner.run(["base", "+field-create", "--base-token", "bas", "--table-id", tname("products"),
                    "--json", json.dumps({"name": "客户自建", "type": "text"})])
        del fake.tables[tname("products")]["schema"]["草稿ID"]
        ops = plan_schema_changes(BP, read_live_schema(runner, "bas"))
        self.assertEqual([o["field"]["name"] for o in ops], ["草稿ID"])
        self.assertEqual(apply_changes(runner, "bas", ops), 1)
        schema = fake.schema(tname("products"))
        self.assertIn("客户自建", schema)
        self.assertIn("草稿ID", schema)

    def test_view_gets_filter_and_group(self):
        fake, runner = make()
        apply_changes(runner, "bas", plan_schema_changes(BP, {}))
        view = fake.tables[tname("fields")]["views"]["商品确认视图"]
        self.assertEqual(view["group"], BP["views"][0]["group"])  # 按款分组，没有筛选
        for bv in BP["views"]:
            self.assertEqual(fake.tables[tname("fields")]["views"][bv["name"]]["visible_fields"], bv["visible_fields"])

    def test_type_conflict_from_real_read(self):
        fake, runner = make()
        apply_changes(runner, "bas", plan_schema_changes(BP, {}))
        fake.tables[tname("products")]["schema"]["草稿ID"] = "number"
        with self.assertRaises(SchemaConflict):
            plan_schema_changes(BP, read_live_schema(runner, "bas"))

    def test_apply_error_propagates(self):
        fake, runner = make()
        bad = [{"op": "create_field", "table": "不存在的表", "field": {"name": "x", "type": "text"}}]
        with self.assertRaises(BaseError):
            apply_changes(runner, "bas", bad)

    def test_view_commands_use_real_view_id_not_name(self):
        fake, runner = make()
        apply_changes(runner, "bas", plan_schema_changes(BP, {}))
        extra = {"name": "筛选测试视图", "type": "grid",
                 "filter": {"logic": "and", "conditions": [["状态", "==", "缺"]]},
                 "group": BP["views"][0]["group"],
                 "visible_fields": ["款", "字段名", "值"]}
        apply_changes(runner, "bas", [{"op": "create_view", "table": tname("fields"), "view": extra}])
        ids = set()
        for cmd in ("+view-set-filter", "+view-set-group", "+view-set-visible-fields"):
            calls = fake.calls(cmd)
            self.assertTrue(calls, cmd)
            for c in calls:
                vid = c[c.index("--view-id") + 1]
                self.assertTrue(vid.startswith("vew_"), f"{cmd} 用了视图名称: {vid}")
                ids.add(vid)
        self.assertEqual(ids, {"vew_" + BP["views"][0]["name"], "vew_筛选测试视图"})

    def test_create_view_falls_back_to_view_list_for_real_id(self):
        class NoIdCreateLark(FakeLark):
            def _view_create(self, flags):
                super()._view_create(flags)
                return {}

        fake = NoIdCreateLark()
        runner = LarkRunner(exec=fake)
        apply_changes(runner, "bas", plan_schema_changes(BP, {}))
        self.assertTrue(fake.calls("+view-list"))
        for cmd in ("+view-set-group", "+view-set-visible-fields"):
            for c in fake.calls(cmd):
                self.assertEqual(c[c.index("--view-id") + 1], "vew_" + BP["views"][0]["name"])

    def test_create_view_raises_clear_error_when_id_not_found(self):
        class LostViewLark(FakeLark):
            def _view_create(self, flags):
                return {}

        runner = LarkRunner(exec=LostViewLark())
        with self.assertRaisesRegex(ValueError, "view id"):
            apply_changes(runner, "bas", plan_schema_changes(BP, {}))

    def test_view_commands_reject_bare_view_name(self):
        fake, runner = make()
        apply_changes(runner, "bas", plan_schema_changes(BP, {}))
        with self.assertRaises(BaseError):
            runner.run(["base", "+view-set-group", "--base-token", "bas",
                        "--table-id", tname("fields"), "--view-id", BP["views"][0]["name"],
                        "--json", json.dumps({"group_config": []})])

    def test_apply_rejects_unknown_op(self):
        _, runner = make()
        with self.assertRaises(ValueError):
            apply_changes(runner, "bas", [{"op": "delete_field", "table": "t"}])


if __name__ == "__main__":
    unittest.main()
