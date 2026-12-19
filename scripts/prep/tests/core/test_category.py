import json
import tempfile
import unittest
from pathlib import Path

from core import live_catalog
from core.category import pick_category
from core.merge import merge_cell
from tests.fake_doudian import FakeDoudian

CONFIG = Path(__file__).resolve().parents[4] / "resources" / "config"
HINTS = json.loads((CONFIG / "category-hints.json").read_text(encoding="utf-8"))
SOURCES = ["人工", "ERP", "水洗标OCR", "看图", "默认值"]


def cands(*cids):
    return [{"cid": c, "path": f"p{c}"} for c in cids]


class CandidatesTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.catalog = live_catalog.LiveCatalog(
            cli=FakeDoudian(), cache_dir=Path(self.tmp.name) / "cache")

    def tearDown(self):
        self.tmp.cleanup()

    def test_hint_paths_resolve_through_live_tree(self):
        for key, paths in HINTS.items():
            self.assertIsInstance(paths, list, key)
            self.assertTrue(all(isinstance(p, str) and " > " in p for p in paths), key)
            got = self.catalog.candidates_for(key, HINTS)
            self.assertTrue(got, key)
            self.assertTrue(all(c["path"].startswith("服装 > ") for c in got), key)

    def test_full_path_matches_live_tree(self):
        r = self.catalog.candidates_for("服装 > 女装 > 半身裙", HINTS)
        self.assertEqual(r, [{"cid": 1000003347, "path": "服装 > 女装 > 半身裙"}])

    def test_coarse_category_gives_candidates(self):
        r = self.catalog.candidates_for("外套", HINTS)
        self.assertIn(1000003351, [c["cid"] for c in r])
        self.assertTrue(all(c["path"].startswith("服装 > 女装") for c in r))

    def test_unknown_gives_empty(self):
        self.assertEqual(self.catalog.candidates_for("鞋", HINTS), [])
        self.assertEqual(self.catalog.candidates_for("服装 > 女装 > 不存在", HINTS), [])


class PickTest(unittest.TestCase):
    def test_single_candidate_no_vision(self):
        r = pick_category(cands(1), None, 0.8)
        self.assertEqual(r["value"], 1)
        self.assertTrue(r["needs_confirm"])

    def test_full_path_source_erp(self):
        c = [{"cid": 1000003347, "path": "服装 > 女装 > 半身裙"}]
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
