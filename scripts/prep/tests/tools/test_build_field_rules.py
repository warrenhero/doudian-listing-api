import json
import unittest
from pathlib import Path

from tools.build_field_rules import build_rules

SKILL = Path(__file__).resolve().parents[4]
KLASS = json.loads((SKILL / "resources" / "config" / "klass-map.json").read_text(encoding="utf-8"))
CATEGORY = SKILL.parents[2] / "docs" / "抖店字段" / "template" / "categories" / "1000003351.json"


@unittest.skipUnless(CATEGORY.is_file(), f"缺少本地类目样例（不在仓库内）: {CATEGORY}")
class BuildFieldRulesTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        data = json.loads(CATEGORY.read_text(encoding="utf-8"))
        cls.rules = build_rules(data, KLASS, "卫衣")
        cls.fields = {f["key"]: f for f in cls.rules["fields"]}

    def test_collar_select_klass3(self):
        f = self.fields["领型"]
        self.assertEqual(f["type"], "select")
        self.assertEqual(f["klass"], 3)
        self.assertIn("圆领", f["options"])
        self.assertTrue(all(isinstance(o, str) for o in f["options"]))

    def test_header(self):
        self.assertEqual(self.rules["category"], "卫衣")
        self.assertIn("rules_version", self.rules)

    def test_multi_flag(self):
        self.assertTrue(self.fields["风格"]["multi"])
        self.assertNotIn("multi", self.fields["领型"])

    def test_composition_keeps_substructure(self):
        f = self.fields["面料材质"]
        self.assertEqual(f["type"], "composition")
        self.assertTrue(f["required"])
        self.assertEqual(f["klass"], 1)
        self.assertIn("composition", f)

    def test_measure_is_text_and_unmapped_klass0(self):
        self.assertEqual(self.fields["克重"]["type"], "text")
        self.assertEqual(self.fields["安全等级"]["klass"], 0)

    def test_accessory_vision_options_all_exist_in_platform_dropdown(self):
        dropdown = {o["name"] for p in json.loads(CATEGORY.read_text(encoding="utf-8"))["properties"]
                    if p["name"] == "辅料材质" for o in p["options"]}
        vo = json.loads((SKILL / "resources" / "config" / "vision-options.json").read_text(encoding="utf-8"))
        rules = build_rules(json.loads(CATEGORY.read_text(encoding="utf-8")), KLASS, "卫衣", vo)
        subset = {f["key"]: f for f in rules["fields"]}["辅料材质"]["vision_options"]
        self.assertTrue(subset)
        self.assertEqual([], [o for o in subset if o not in dropdown])
        self.assertEqual(subset, [o for o in vo["辅料材质"] if o in dropdown])  # 不在下拉里的候选被丢弃，不会补上

    def test_allow_custom_and_id_copied(self):
        f = self.fields["领型"]
        self.assertIn("allow_custom", f)
        self.assertIn("id", f)


if __name__ == "__main__":
    unittest.main()
