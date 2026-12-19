import sys, json, tempfile, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from cli.gen_field_rules import build_rules, write_rules

CATEGORY = {
    "category_id": 1, "path": ["服装", "女装", "卫衣"],
    "properties": [
        {"id": "785", "name": "面料材质", "required": True, "allow_custom": True,
         "input": "composition", "options": [],
         "composition": [{"name": "面料材质", "modules": [{"input_type": "enum_diy",
            "required": True, "unit_options": [], "options": ["棉", "亚麻"]}]}]},
        {"id": "1472", "name": "品牌", "required": True, "allow_custom": False,
         "input": "search", "options": [{"id": "1", "name": "无品牌"}]},
        {"id": "981", "name": "领型", "required": False, "allow_custom": True,
         "input": "single", "options": [{"id": "1", "name": "圆领"}]},
        {"id": "1766", "name": "流行元素", "required": False, "allow_custom": True,
         "input": "multi", "options": [{"id": "1", "name": "刺绣"}, {"id": "2", "name": "印花"}]},
        {"id": "9999", "name": "未知属性", "required": False, "allow_custom": False,
         "input": "text", "options": []},
    ],
}

class BuildRulesTest(unittest.TestCase):
    def test_types_and_klass(self):
        rules = build_rules(CATEGORY, {"面料材质": 1, "品牌": 2, "领型": 3, "流行元素": 3})
        by = {f["key"]: f for f in rules["fields"]}
        self.assertEqual(by["面料材质"]["type"], "composition")
        self.assertEqual(by["品牌"]["type"], "select")
        self.assertEqual(by["领型"]["type"], "select")
        self.assertFalse(by["领型"].get("multi"))
        self.assertTrue(by["流行元素"]["multi"])
        self.assertEqual(by["流行元素"]["options"], ["刺绣", "印花"])
        self.assertEqual(by["领型"]["klass"], 3)
        self.assertEqual(rules["rules_version"], "auto-2")

    def test_unknown_property_klass_zero(self):
        rules = build_rules(CATEGORY, {})
        by = {f["key"]: f for f in rules["fields"]}
        self.assertEqual(by["未知属性"]["klass"], 0)

    def test_existing_file_not_overwritten_without_force(self):
        with tempfile.TemporaryDirectory() as tmp:
            cats = Path(tmp, "cats"); out = Path(tmp, "out")
            cats.mkdir(); out.mkdir()
            (cats / "1.json").write_text(json.dumps(CATEGORY, ensure_ascii=False), encoding="utf-8")
            (out / "1.json").write_text('{"keep": true}', encoding="utf-8")
            result = write_rules(cats, out, {})
            self.assertEqual(result["skipped"], 1)
            self.assertEqual(json.loads((out / "1.json").read_text(encoding="utf-8")), {"keep": True})

    def test_unknown_properties_reported(self):
        with tempfile.TemporaryDirectory() as tmp:
            cats = Path(tmp, "cats"); out = Path(tmp, "out")
            cats.mkdir(); out.mkdir()
            (cats / "1.json").write_text(json.dumps(CATEGORY, ensure_ascii=False), encoding="utf-8")
            result = write_rules(cats, out, {})
            self.assertIn("未知属性", result["unknown"])

    def test_same_leaf_name_gets_separate_cid_files(self):
        # 童装/女装/男装都有「夹克」，按叶子名写会互相覆盖，必须按 cid 落文件
        with tempfile.TemporaryDirectory() as tmp:
            cats = Path(tmp, "cats"); out = Path(tmp, "out")
            cats.mkdir(); out.mkdir()
            a = json.loads(json.dumps(CATEGORY)); a["category_id"] = 11; a["path"] = ["服装", "童装", "夹克"]
            b = json.loads(json.dumps(CATEGORY)); b["category_id"] = 12; b["path"] = ["服装", "女装", "夹克"]
            (cats / "11.json").write_text(json.dumps(a, ensure_ascii=False), encoding="utf-8")
            (cats / "12.json").write_text(json.dumps(b, ensure_ascii=False), encoding="utf-8")
            result = write_rules(cats, out, {})
            self.assertEqual(result["created"], 2)
            self.assertTrue((out / "11.json").is_file())
            self.assertTrue((out / "12.json").is_file())

    def test_handwritten_leaf_file_does_not_block_cid_rule(self):
        # 手工叶子规则不能挡住同叶子的其他类目：童装/男装卫衣取值与女装不同，必须各有 cid 规则
        with tempfile.TemporaryDirectory() as tmp:
            cats = Path(tmp, "cats"); out = Path(tmp, "out")
            cats.mkdir(); out.mkdir()
            (cats / "1.json").write_text(json.dumps(CATEGORY, ensure_ascii=False), encoding="utf-8")
            (out / "卫衣.json").write_text('{"keep": true}', encoding="utf-8")
            result = write_rules(cats, out, {})
            self.assertEqual(result["created"], 1)
            self.assertEqual(result["skipped"], 0)
            self.assertTrue((out / "1.json").is_file())
            self.assertEqual(json.loads((out / "卫衣.json").read_text(encoding="utf-8")), {"keep": True})


class FakeStore:
    def read_field_rows(self, rid):
        return {"类目": {"值": "12"}}


class FakeCatalog:
    def __init__(self):
        self.calls = []

    def path_for(self, cid):
        return "服装 > 女装 > 夹克"

    def rules(self, cid, path=None):
        self.calls.append(("rules", cid, path))
        return {"category": "夹克", "rules_version": "live-1", "fields": []}

    def rules_file(self, cid, path=None):
        self.calls.append(("rules_file", cid, path))
        return f"/cache/field-rules/{cid}.json"


class RulesLookupTest(unittest.TestCase):
    def _lookup(self):
        from unittest.mock import patch
        import cli._common as common
        catalog = FakeCatalog()
        with patch.object(common.live_catalog, "get_catalog", return_value=catalog):
            return (common.rules_for(FakeStore(), "rid"), common.rules_file_for(FakeStore(), "rid"),
                    catalog)

    def test_rules_come_from_live_catalog_and_append_manual_required(self):
        (name, rules), path, catalog = self._lookup()
        self.assertEqual(name, "夹克")
        self.assertEqual(rules["rules_version"], "live-1")
        self.assertIn("包邮", [f["key"] for f in rules["fields"]])
        self.assertEqual(path, "/cache/field-rules/12.json")
        self.assertIn(("rules", "12", "服装 > 女装 > 夹克"), catalog.calls)
        self.assertIn(("rules_file", "12", "服装 > 女装 > 夹克"), catalog.calls)
