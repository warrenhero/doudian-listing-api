import json
import unittest
from pathlib import Path

from core.category import candidates_for, pick_category
from core.merge import merge_cell

CONFIG = Path(__file__).resolve().parents[4] / "resources" / "config"
INDEX = json.loads((CONFIG / "categories_index.json").read_text(encoding="utf-8"))
HINTS = json.loads((CONFIG / "category-hints.json").read_text(encoding="utf-8"))
SOURCES = ["人工", "ERP", "水洗标OCR", "看图", "默认值"]


def cands(*cids):
    return [{"cid": c, "path": f"p{c}"} for c in cids]


class CandidatesTest(unittest.TestCase):
    def test_hint_cids_exist_in_index(self):
        ids = {e["category_id"] for e in INDEX}
        for key, cids in HINTS.items():
            for cid in cids:
                self.assertIn(cid, ids, key)

    def test_full_path_matches_index(self):
        r = candidates_for("服装 > 女装 > 半身裙", HINTS, INDEX)
        self.assertEqual(r, [{"cid": 1000003347, "path": "服装 > 女装 > 半身裙"}])

    def test_coarse_category_gives_candidates(self):
        r = candidates_for("外套", HINTS, INDEX)
        self.assertIn(1000003351, [c["cid"] for c in r])
        self.assertTrue(all(c["path"].startswith("服装 > 女装") for c in r))

    def test_unknown_gives_empty(self):
        self.assertEqual(candidates_for("鞋", HINTS, INDEX), [])
        self.assertEqual(candidates_for("服装 > 女装 > 不存在", HINTS, INDEX), [])


class PickTest(unittest.TestCase):
    def test_single_candidate_no_vision(self):
        r = pick_category(cands(1), None, 0.8)
        self.assertEqual(r["value"], 1)
        self.assertTrue(r["needs_confirm"])

    def test_full_path_source_erp(self):
        c = candidates_for("服装 > 女装 > 半身裙", HINTS, INDEX)
        r = pick_category(c, None, 0.8, source="ERP")
        self.assertEqual((r["value"], r["source"]), (1000003347, "ERP"))

    def test_high_conf_vision_picks_but_needs_confirm(self):
        r = pick_category(cands(1, 2), {"cid": 2, "confidence": 0.9, "evidence": "e"}, 0.8)
        self.assertEqual((r["value"], r["source"], r["confidence"]), (2, "看图", 0.9))
        self.assertTrue(r["needs_confirm"])

    def test_vision_outside_candidates_pending(self):
        r = pick_category(cands(1, 2), {"cid": 9, "confidence": 0.99}, 0.8)
        self.assertIsNone(r["value"])
        self.assertTrue(r["pending"])
        self.assertEqual(r["candidates"], cands(1, 2))

    def test_low_conf_pending_lists_candidates(self):
        r = pick_category(cands(1, 2), {"cid": 1, "confidence": 0.3}, 0.8)
        self.assertIsNone(r["value"])
        self.assertTrue(r["pending"])
        self.assertEqual(r["candidates"], cands(1, 2))
        self.assertEqual(r["confidence"], 0.3)

    def test_no_vision_multi_candidates_pending(self):
        r = pick_category(cands(1, 2), None, 0.8)
        self.assertTrue(r["pending"])

    def test_manual_category_kept(self):
        existing = {"value": 5, "source": "人工", "confidence": None, "evidence": ""}
        incoming = pick_category(cands(1, 2), {"cid": 2, "confidence": 0.95}, 0.8)
        self.assertEqual(merge_cell(existing, incoming, SOURCES), existing)


if __name__ == "__main__":
    unittest.main()
