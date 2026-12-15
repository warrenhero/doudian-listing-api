import unittest

from core.rules import load_rules
from core.title import render_title, split_name

TEMPLATE = "曲阳 ANGE SUNNY 【{明星同款}{品牌}{材质}{爆款词}{衣服特征}】"
FULL = {"明星同款": "明星同款", "品牌": "ANGE SUNNY", "材质": "羊毛",
        "爆款词": "爆款词", "衣服特征": "字母拼接半裙"}


class RenderTitleTest(unittest.TestCase):
    def test_full_slots(self):
        r = render_title(TEMPLATE, FULL)
        self.assertEqual(r.text, "曲阳 ANGE SUNNY 【明星同款ANGE SUNNY羊毛爆款词字母拼接半裙】")
        self.assertEqual(r.missing, [])

    def test_material_not_ready(self):
        slots = {k: v for k, v in FULL.items() if k != "材质"}
        r = render_title(TEMPLATE, slots)
        self.assertEqual(r.text, "曲阳 ANGE SUNNY 【明星同款ANGE SUNNY爆款词字母拼接半裙】")
        self.assertEqual(r.missing, ["材质"])

    def test_empty_name_reported(self):
        r = render_title(TEMPLATE, {**FULL, "衣服特征": ""})
        self.assertEqual(r.missing, ["衣服特征"])

    def test_seed_placeholders_are_empty_and_render_nothing(self):
        slots = load_rules()["title"]["slots"]
        self.assertEqual((slots["明星同款"], slots["爆款词"]), ("", ""))
        r = render_title(TEMPLATE, {**slots, "材质": "羊毛", "衣服特征": "字母拼接半裙"})
        self.assertEqual(r.text, "曲阳 ANGE SUNNY 【ANGE SUNNY羊毛字母拼接半裙】")
        self.assertNotIn("  ", r.text)


class SplitNameTest(unittest.TestCase):
    def test_star_prefix_split(self):
        self.assertEqual(split_name("宋妍霏同款 火柴人刺绣卫衣"), ("宋妍霏同款 ", "火柴人刺绣卫衣"))

    def test_star_prefix_without_space(self):
        self.assertEqual(split_name("宋妍霏同款火柴人刺绣卫衣"), ("宋妍霏同款 ", "火柴人刺绣卫衣"))

    def test_no_star_prefix(self):
        self.assertEqual(split_name("火柴人刺绣卫衣"), ("", "火柴人刺绣卫衣"))

    def test_star_only_is_feature(self):
        self.assertEqual(split_name("宋妍霏同款"), ("", "宋妍霏同款"))


class SeedTemplateTest(unittest.TestCase):
    def test_seed_template_renders_customer_title(self):
        rules = load_rules()["title"]
        star, feature = split_name("宋妍霏同款 火柴人刺绣卫衣")
        r = render_title(rules["template"], {**rules["slots"], "明星同款": star,
                                             "材质": "低弹丝", "衣服特征": feature})
        self.assertEqual(r.text, "曲阳 ANGE SUNNY 【宋妍霏同款 低弹丝火柴人刺绣卫衣】")
        self.assertEqual(r.missing, [])


if __name__ == "__main__":
    unittest.main()
