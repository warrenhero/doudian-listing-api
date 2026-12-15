import json
import unittest
from pathlib import Path

from core.vision_gate import gate_vision

SAMPLE = Path(__file__).resolve().parents[4] / "resources" / "examples" / "field-rules-sample.json"
SPECS = json.loads(SAMPLE.read_text(encoding="utf-8"))["fields"]


def item(key, value, conf, ev="e"):
    return {"key": key, "value": value, "confidence": conf, "evidence": ev}


class VisionGateTest(unittest.TestCase):
    def test_high_confidence_accepted(self):
        out = gate_vision({"items": [item("领型", "V领", 0.93, "领口呈V形")]}, SPECS, 0.8)
        self.assertEqual(out, {"领型": {"value": "V领", "source": "看图", "confidence": 0.93, "evidence": "领口呈V形"}})

    def test_low_confidence_pending_without_value(self):
        cell = gate_vision({"items": [item("领型", "V领", 0.5)]}, SPECS, 0.8)["领型"]
        self.assertIsNone(cell["value"])
        self.assertTrue(cell["pending"])
        self.assertEqual(cell["candidate"], "V领")
        self.assertIsNone(cell["source"])

    def test_class_not_3_dropped(self):
        self.assertEqual(gate_vision({"items": [item("材质成分", "棉", 0.99)]}, SPECS, 0.8), {})

    def test_unknown_key_dropped(self):
        self.assertEqual(gate_vision({"items": [item("不存在", "x", 0.99)]}, SPECS, 0.8), {})

    def test_option_not_in_list_is_pending(self):
        cell = gate_vision({"items": [item("领型", "荷叶领", 0.99)]}, SPECS, 0.8)["领型"]
        self.assertIsNone(cell["value"])
        self.assertTrue(cell["pending"])
        self.assertEqual(cell["candidate"], "荷叶领")

    def test_empty_vision_output(self):
        self.assertEqual(gate_vision({"items": []}, SPECS, 0.8), {})
        self.assertEqual(gate_vision({}, SPECS, 0.8), {})

    def test_all_low_confidence_all_pending(self):
        specs = SPECS + [{"key": "袖型", "type": "text", "klass": 3}]
        out = gate_vision({"items": [item("领型", "V领", 0.1), item("袖型", "长袖", 0.2)]}, specs, 0.8)
        self.assertEqual(set(out), {"领型", "袖型"})
        self.assertTrue(all(c["pending"] and c["value"] is None for c in out.values()))

    def test_missing_confidence_is_pending(self):
        cell = gate_vision({"items": [{"key": "领型", "value": "V领"}]}, SPECS, 0.8)["领型"]
        self.assertTrue(cell["pending"])
        self.assertIsNone(cell["confidence"])

    def test_multi_select(self):
        specs = [{"key": "元素", "type": "select", "multi": True, "klass": 3, "options": ["a", "b"]}]
        ok = gate_vision({"items": [item("元素", ["a", "b"], 0.9)]}, specs, 0.8)["元素"]
        self.assertEqual(ok["value"], ["a", "b"])
        bad = gate_vision({"items": [item("元素", ["a", "z"], 0.9)]}, specs, 0.8)["元素"]
        self.assertTrue(bad["pending"])
        self.assertEqual(bad["candidate"], ["a", "z"])

    def test_vision_options_limit_the_choice(self):
        specs = [{"key": "辅料", "type": "select", "multi": True, "klass": 3,
                  "options": ["PU革", "金属纤维"], "vision_options": ["PU革"]}]
        cell = gate_vision({"items": [item("辅料", ["金属纤维"], 0.99)]}, specs, 0.7)["辅料"]
        self.assertTrue(cell["pending"])

    def test_unmatched_part_makes_the_whole_field_pending(self):
        specs = [{"key": "辅料", "type": "select", "multi": True, "klass": 3, "options": ["PU革"]}]
        for value in (["PU革"], None):
            reply = {"items": [dict(item("辅料", value, 0.99), unmatched=["金属拉链"])]}
            cell = gate_vision(reply, specs, 0.7)["辅料"]
            self.assertIsNone(cell["value"])
            self.assertTrue(cell["pending"])
            self.assertEqual(cell["candidate"], value)
            self.assertEqual(cell["unmatched"], ["金属拉链"])

    def test_always_confirm_field_is_pending_even_when_confident(self):
        cell = gate_vision({"items": [item("领型", "V领", 0.99, "领口呈V形")]}, SPECS, 0.7,
                           always_confirm=["领型"])["领型"]
        self.assertIsNone(cell["value"])
        self.assertTrue(cell["pending"])
        self.assertEqual(cell["candidate"], "V领")
        self.assertTrue(cell["confirm_required"])

    def test_always_confirm_does_not_touch_other_fields(self):
        specs = SPECS + [{"key": "袖型", "type": "text", "klass": 3}]
        out = gate_vision({"items": [item("领型", "V领", 0.99), item("袖型", "长袖", 0.9)]}, specs, 0.7,
                          always_confirm=["领型"])
        self.assertEqual(out["袖型"]["value"], "长袖")

    def test_text_accepted_as_is(self):
        specs = [{"key": "袖型", "type": "text", "klass": 3}]
        self.assertEqual(gate_vision({"items": [item("袖型", "长袖", 0.9)]}, specs, 0.8)["袖型"]["value"], "长袖")


if __name__ == "__main__":
    unittest.main()
