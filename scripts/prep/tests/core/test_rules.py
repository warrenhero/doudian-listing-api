import json
import unittest

from core.rules import load_rules


class LoadRulesTest(unittest.TestCase):
    def test_seed_only(self):
        r = load_rules()
        self.assertEqual(r["title"]["slots"]["品牌"], "ANGE SUNNY")
        self.assertEqual(r["defaults"]["草稿价"], 99999)
        self.assertEqual(r["vision_threshold"], 0.7)

    def test_rules_row_overrides_seed(self):
        base = load_rules()
        rows = [{"规则键": "title", "配置JSON": json.dumps({"slots": {"明星同款": "某明星同款"}}, ensure_ascii=False)}]
        r = load_rules(rows)
        self.assertEqual(r["title"]["slots"]["明星同款"], "某明星同款")
        self.assertEqual(r["title"]["slots"]["爆款词"], "")
        self.assertEqual(r["title"]["template"], base["title"]["template"])
        self.assertEqual(r["defaults"], base["defaults"])

    def test_row_accepts_dict_config(self):
        r = load_rules([{"规则键": "vision_threshold", "配置JSON": 0.9}])
        self.assertEqual(r["vision_threshold"], 0.9)


if __name__ == "__main__":
    unittest.main()
