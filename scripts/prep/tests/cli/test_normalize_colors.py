import sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from cli.normalize_colors import resolve_color, plan_color_changes, apply_color_changes

OPTIONS = {"白色", "米白色", "黑色", "藏青色", "酒红色"}
ALIAS = {"米白": "米白色", "藏青": "藏青色", "酒红": "酒红色", "奶白": "奶白色"}

class ResolveColorTest(unittest.TestCase):
    def test_exact(self):
        self.assertEqual(resolve_color("米白色", OPTIONS, ALIAS),
                         {"value": "米白色", "source": "exact", "reason": ""})

    def test_alias(self):
        self.assertEqual(resolve_color("米白", OPTIONS, ALIAS),
                         {"value": "米白色", "source": "alias", "reason": ""})

    def test_alias_target_missing_from_options(self):
        r = resolve_color("奶白", OPTIONS, ALIAS)
        self.assertIsNone(r["value"])
        self.assertIn("不在类目选项", r["reason"])

    def test_no_fuzzy_guess(self):
        r = resolve_color("米白偏黄", OPTIONS, ALIAS)
        self.assertIsNone(r["value"])
        self.assertEqual(r["source"], None)

class PlanChangesTest(unittest.TestCase):
    def test_groups_and_dedupes(self):
        rows = [{"商品编码": "a", "颜色": "米白"}, {"商品编码": "b", "颜色": "米白"},
                {"商品编码": "c", "颜色": "米白偏黄"}]
        plan = plan_color_changes(rows, OPTIONS, ALIAS)
        self.assertEqual(plan["changes"], [{"code": "a", "from": "米白", "to": "米白色"},
                                           {"code": "b", "from": "米白", "to": "米白色"}])
        self.assertEqual([p["code"] for p in plan["pending"]], ["c"])

    def test_list_color_from_base_is_flattened(self):
        rows = [{"商品编码": "a", "颜色": ["米白"]}]
        plan = plan_color_changes(rows, OPTIONS, ALIAS)
        self.assertEqual(plan["changes"], [{"code": "a", "from": "米白", "to": "米白色"}])

    def test_rows_missing_code_or_color_are_pending(self):
        rows = [{"商品编码": "a"}, {"颜色": "米白"}]
        plan = plan_color_changes(rows, OPTIONS, ALIAS)
        self.assertEqual([p["reason"] for p in plan["pending"]], ["缺颜色", "缺商品编码"])


class ComboColorTest(unittest.TestCase):
    OPTIONS = {"黑色", "杏色", "藏青色", "米白色", "白色"}
    ALIAS = {"海军蓝": "藏青色", "象牙白": "米白色", "米白": "米白色"}

    def test_combo_in_options_is_exact(self):
        options = self.OPTIONS | {"黑色/杏色"}
        self.assertEqual(resolve_color("黑色/杏色", options, self.ALIAS),
                         {"value": "黑色/杏色", "source": "combo", "reason": ""})

    def test_combo_segments_follow_alias_and_fullwidth_slash(self):
        r = resolve_color("海军蓝／象牙白", self.OPTIONS, self.ALIAS, allow_custom=True)
        self.assertEqual(r["value"], "藏青色/米白色")
        self.assertEqual(r["source"], "custom")

    def test_combo_custom_blocked_when_category_cannot_add_values(self):
        r = resolve_color("黑色/杏色", self.OPTIONS, self.ALIAS, allow_custom=True, disable_add=True)
        self.assertIsNone(r["value"])
        self.assertIn("不允许新增", r["reason"])

    def test_combo_blocked_when_custom_not_allowed(self):
        r = resolve_color("黑色/杏色", self.OPTIONS, self.ALIAS, allow_custom=False)
        self.assertIsNone(r["value"])

    def test_single_color_still_never_becomes_custom(self):
        r = resolve_color("岩石灰", self.OPTIONS, self.ALIAS, allow_custom=True)
        self.assertIsNone(r["value"])

    def test_plan_reports_custom_colors_separately(self):
        rows = [{"商品编码": "a", "颜色": "黑色/杏色"}]
        plan = plan_color_changes(rows, self.OPTIONS, self.ALIAS, allow_custom=True)
        self.assertEqual(plan["pending"], [])
        self.assertEqual(plan["custom"], [{"code": "a", "color": "黑色/杏色"}])

    def test_plan_normalizes_combo_segments_before_writing(self):
        rows = [{"商品编码": "a", "颜色": "海军蓝/象牙白"}]
        plan = plan_color_changes(rows, self.OPTIONS, self.ALIAS, allow_custom=True)
        self.assertEqual(plan["changes"], [{"code": "a", "from": "海军蓝/象牙白", "to": "藏青色/米白色"}])
        self.assertEqual(plan["custom"], [{"code": "a", "color": "藏青色/米白色"}])


class ColorAliasTableTest(unittest.TestCase):
    def test_all_alias_targets_exist_in_category_options(self):
        import json
        root = Path(__file__).resolve().parents[4]
        std = set()
        for p in (root / "references" / "draft" / "categories").glob("*.json"):
            d = json.loads(p.read_text(encoding="utf-8"))
            for dim in d["spec"]["dimensions"]:
                if "颜色" in dim["name"]:
                    std.update(v["name"] for v in dim.get("values") or [])
        alias = json.loads((root / "resources" / "config" / "color-alias.json").read_text(encoding="utf-8"))
        bad = {k: v for k, v in alias.items() if v not in std}
        self.assertEqual(bad, {})

    def test_real_erp_combo_color_normalizes(self):
        import json
        root = Path(__file__).resolve().parents[4]
        alias = json.loads((root / "resources" / "config" / "color-alias.json").read_text(encoding="utf-8"))
        std = {"该颜色"}
        r = resolve_color("海军蓝/象牙白", std, alias, allow_custom=True)
        self.assertEqual((r["value"], r["source"]), ("藏青色/米白色", "custom"))


class CapabilityTest(unittest.TestCase):
    def test_reads_color_dimension_from_live_update_rule(self):
        from core.live_catalog import color_capability_from_rule
        rule = {"product_spec_rule": {"support_property_diy": True, "required_spec_details": [
            {"sell_property_name": "颜色分类", "support_diy": True,
             "property_values": [{"sell_property_value_name": "黑色"}]},
            {"sell_property_name": "尺码大小", "support_diy": False, "property_values": []}]}}
        self.assertEqual(color_capability_from_rule(rule),
                         {"options": {"黑色"}, "allow_custom": True, "disable_add": False})

    def test_disable_add_when_support_property_diy_is_false(self):
        from core.live_catalog import color_capability_from_rule
        rule = {"product_spec_rule": {"support_property_diy": False, "required_spec_details": [
            {"sell_property_name": "颜色分类", "support_diy": True,
             "property_values": [{"sell_property_value_name": "黑色"}]}]}}
        self.assertEqual(color_capability_from_rule(rule),
                         {"options": {"黑色"}, "allow_custom": True, "disable_add": True})

    def test_missing_color_dimension_returns_none(self):
        from core.live_catalog import color_capability_from_rule
        rule = {"product_spec_rule": {"required_spec_details": [
            {"sell_property_name": "尺码大小", "property_values": []}]}}
        self.assertIsNone(color_capability_from_rule(rule))


class ResolveCategoryTest(unittest.TestCase):
    class Store:
        def __init__(self, rows): self.rows = rows
        def read_field_rows(self, rid): return self.rows

    def test_given_category_wins(self):
        from cli.normalize_colors import resolve_category_id
        self.assertEqual(resolve_category_id("1000003351", self.Store({}), "rid"), "1000003351")

    def test_reads_category_field_row_when_omitted(self):
        from cli.normalize_colors import resolve_category_id
        store = self.Store({"类目": {"值": "1000003351"}})
        self.assertEqual(resolve_category_id(None, store, "rid"), "1000003351")

    def test_missing_category_is_explicit_error(self):
        from cli.normalize_colors import resolve_category_id
        from cli._common import CliError
        with self.assertRaises(CliError):
            resolve_category_id(None, self.Store({}), "rid")


class ApplyChangesTest(unittest.TestCase):
    def test_write_failures_are_reported(self):
        class Store:
            def __init__(self, results): self.results = results; self.calls = []
            def update_sku_color(self, rid, code, color):
                self.calls.append((rid, code, color)); return self.results.get(code, 0)

        plan = {"changes": [{"code": "a", "from": "米白", "to": "米白色"},
                            {"code": "b", "from": "藏青", "to": "藏青色"}], "pending": []}
        store = Store({"a": 1})
        result = apply_color_changes(store, "rid", plan)
        self.assertEqual(result["changed"], 1)
        self.assertEqual(result["failed"], ["b"])
