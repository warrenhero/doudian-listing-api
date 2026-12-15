import sys, json, tempfile, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from cli.sync_category_assets import select_categories, sync_categories, audit_categories

INDEX = [
    {"category_id": 1, "path": "服装 > 女装 > 夹克"},
    {"category_id": 2, "path": "服装 > 女装 > 休闲裤"},
    {"category_id": 3, "path": "服装 > 内衣裤袜 > 保暖内衣"},
    {"category_id": 4, "path": "服装 > 女装 > T恤/Polo衫"},
    {"category_id": 5, "path": "服装 > 女装 > 连衣裙"},
    {"category_id": 6, "path": "服装 > 服装配饰 > 手套"},
    {"category_id": 7, "path": "服装 > 女装 > 大衣"},
    {"category_id": 8, "path": "服装 > 特殊服装 > 婚纱/礼服"},
    {"category_id": 9, "path": "鞋 > 女鞋 > 运动鞋"},
]

class SelectCategoriesTest(unittest.TestCase):
    def test_groups_by_second_level_and_keeps_all_clothing(self):
        groups = select_categories(INDEX)
        self.assertEqual(groups["女装"], [1, 2, 4, 5, 7])
        self.assertEqual(groups["内衣裤袜"], [3])
        self.assertEqual(groups["服装配饰"], [6])
        self.assertEqual(groups["特殊服装"], [8])
        self.assertEqual(groups["男装"], [])
        ids = [i for v in groups.values() for i in v]
        self.assertNotIn(9, ids)          # 服装以外的类目不在本清单
        self.assertEqual(len(ids), len(set(ids)))

class SyncTest(unittest.TestCase):
    def test_copies_only_listed_ids_and_reports_missing(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp, "src"); out = Path(tmp, "out")
            (src / "categories").mkdir(parents=True)
            (src / "categories" / "1.json").write_text('{"category_id":1}', encoding="utf-8")
            result = sync_categories(src, out, {"外套": [1, 999]})
            self.assertEqual(result["copied"], 1)
            self.assertEqual(result["missing"], [999])
            self.assertTrue((out / "1.json").is_file())

class AuditTest(unittest.TestCase):
    def test_flags_missing_dimensions_and_stale_data(self):
        with tempfile.TemporaryDirectory() as tmp:
            cats = Path(tmp)
            def write(cid, path, dims):
                (cats / f"{cid}.json").write_text(json.dumps(
                    {"category_id": cid, "path": path.split(" > "),
                     "spec": {"dimensions": dims, "limits": {}}}, ensure_ascii=False), encoding="utf-8")
            write(1, "服装 > 女装 > 卫衣", [
                {"name": "颜色分类", "values": [{"name": "蓝色"}]},
                {"name": "尺码大小", "values": [{"name": "S"}]}])
            write(2, "服装 > 女装 > 夹克", [{"name": "尺码大小", "values": []}])
            write(3, "服装 > 女装 > 短裤", [
                {"name": "颜色分类", "values": [{"name": "黑色"}]},
                {"name": "尺码大小", "values": [{"name": "S"}]}])
            write(4, "服装 > 女装 > 派克服", [{"name": "尺码大小", "values": [{"name": "S"}]}])
            result = audit_categories(cats)
            by = {c["category_id"]: c for c in result["categories"]}
            self.assertTrue(by[1]["has_color"]); self.assertFalse(by[1]["suspect_stale"])
            self.assertFalse(by[2]["has_color"]); self.assertTrue(by[2]["suspect_stale"])
            self.assertIs(by[4]["suspect_stale"], False)
            self.assertEqual(result["summary"]["no_color"], 2)
            self.assertEqual(result["summary"]["suspect_stale"], 1)
