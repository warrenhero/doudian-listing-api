import json
import unittest
from pathlib import Path

from core.intents import load_intents, resolve_intent

SKILL = Path(__file__).resolve().parents[4]
CONFIG = SKILL / "resources" / "config"
RULES_DIR = SKILL / "references" / "prep" / "field-rules"
INTENTS = json.loads((CONFIG / "intents.json").read_text(encoding="utf-8"))
KLASS = json.loads((CONFIG / "klass-map.json").read_text(encoding="utf-8"))
CATEGORIES = ["半身裙", "卫衣", "针织衫"]
# 2026-12-01 会议：这些候选平台现有选项里没有，需在正常入口新建（A 段先标待确认）
NEEDS_CREATE = {
    ("卫衣", "服装版型", "常规"), ("针织衫", "服装版型", "常规"),
    ("卫衣", "袖型", "常规"),
}


def load_specs(cat):
    data = json.loads((RULES_DIR / f"{cat}.json").read_text(encoding="utf-8"))
    return {f["key"]: f for f in data["fields"]}


def resolve(cat, key):
    spec = load_specs(cat)[key]
    return resolve_intent(spec, INTENTS[cat].get(key))


class IntentsTest(unittest.TestCase):
    def test_candidate_found_filled(self):
        cell = resolve("卫衣", "适用人群")
        self.assertEqual(cell["value"], "女")
        self.assertEqual(cell["source"], "默认值")

    def test_candidate_missing_is_pending_with_new_option_hint(self):
        cell = resolve("卫衣", "服装版型")
        self.assertTrue(cell["pending"])
        self.assertIsNone(cell["value"])
        self.assertEqual(cell["candidate"], "常规")

    def test_no_candidate_in_options_is_pending(self):
        spec = {"key": "厚度", "type": "select", "options": ["厚款"], "allow_custom": True}
        cell = resolve_intent(spec, {"intent": "常规", "candidates": ["常规款"]})
        self.assertTrue(cell["pending"])
        self.assertEqual(cell["candidate"], "常规款")
        self.assertIsNone(cell["value"])

    def test_first_existing_candidate_wins(self):
        spec = {"key": "x", "options": ["b", "c"]}
        cell = resolve_intent(spec, {"intent": "i", "candidates": ["a", "b", "c"]})
        self.assertEqual(cell["value"], "b")

    def test_direct_flag_fills_value_even_when_option_absent(self):
        spec = {"key": "适用年龄", "type": "single", "options": ["18-24"]}
        cell = resolve_intent(spec, {"intent": "18岁以上", "candidates": ["18岁以上"], "direct": True})
        self.assertEqual(cell["value"], "18岁以上")
        self.assertFalse(cell.get("pending"))
        self.assertTrue(cell["needs_create"])

    def test_age_18_plus_is_filled_directly(self):
        for cat in CATEGORIES:
            cell = resolve(cat, "适用年龄")
            self.assertEqual(cell["value"], "18岁以上", cat)
            self.assertFalse(cell.get("pending"), cat)

    def test_brand_ange_quyang_is_filled_directly(self):
        for cat in CATEGORIES:
            cell = resolve(cat, "品牌")
            self.assertEqual(cell["value"], "ANGE QUYANG", cat)
            self.assertFalse(cell.get("pending"), cat)

    def test_season_autumn_winter_is_filled_directly(self):
        for cat in CATEGORIES:
            cell = resolve(cat, "适用季节")
            self.assertEqual(cell["value"], "秋冬", cat)
            self.assertFalse(cell.get("pending"), cat)

    def test_thickness_defaults_to_regular_without_confirmation(self):
        for cat in CATEGORIES:
            cell = resolve(cat, "厚度")
            self.assertEqual(cell["value"], "常规款", cat)
            self.assertFalse(cell.get("pending"), cat)

    def test_sleeve_defaults_to_regular(self):
        self.assertEqual(resolve("针织衫", "袖型")["value"], "常规")
        cell = resolve("卫衣", "袖型")  # 卫衣现有选项无「常规」，需新建
        self.assertTrue(cell["pending"])
        self.assertEqual(cell["candidate"], "常规")

    def test_style_stays_casual(self):
        for cat in CATEGORIES:
            self.assertEqual(resolve(cat, "风格")["value"], "休闲风")

    def test_load_intents(self):
        self.assertEqual(load_intents()["卫衣"]["适用年龄"]["candidates"], ["18岁以上"])

    def test_plus_size_intent_removed(self):
        for cat in ("卫衣", "针织衫"):
            self.assertNotIn("是否加大码", INTENTS[cat])

    def test_all_candidates_are_options_need_create_or_direct(self):
        for cat in CATEGORIES:
            specs = load_specs(cat)
            for key, rule in INTENTS[cat].items():
                self.assertIn(key, specs, (cat, key))
                for cand in rule["candidates"]:
                    if cand in specs[key]["options"] or rule.get("direct"):
                        continue
                    self.assertIn((cat, key, cand), NEEDS_CREATE, (cat, key, cand))

    def test_klass_map_covers_required_fields(self):
        for cat in CATEGORIES:
            for f in load_specs(cat).values():
                if f["required"]:
                    self.assertIn(f["key"], KLASS, (cat, f["key"]))
        self.assertEqual(KLASS["填充物种类"], 4)
        self.assertEqual(KLASS["弹力"], 4)  # 按面料成分推算，不是默认值也不看图

    def test_vision_fields(self):
        for k in ("服装版型", "袖型", "款式", "图案", "组合件数", "服装口袋样式", "厚度"):
            self.assertEqual(KLASS[k], 3, k)
            for cat in CATEGORIES:
                spec = load_specs(cat).get(k)
                if spec:
                    self.assertEqual(spec["klass"], 3, (cat, k))

    def test_no_duplicate_options(self):
        for cat in CATEGORIES:
            for key, spec in load_specs(cat).items():
                options = spec.get("options") or []
                self.assertEqual(len(options), len(set(options)), (cat, key))

    def test_accessory_material_is_not_looked_at(self):
        for cat in CATEGORIES:
            self.assertNotEqual(load_specs(cat)["辅料材质"]["klass"], 3, cat)
            self.assertNotIn("vision_options", load_specs(cat)["辅料材质"], cat)


if __name__ == "__main__":
    unittest.main()
