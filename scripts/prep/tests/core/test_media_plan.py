import tempfile
import unittest
from pathlib import Path

from core.media_plan import match_spec_by_color, plan_media

_ROOT = Path(__file__).resolve().parents[4]
_SHARED_ROOT = _ROOT / "resources" / "shared"


def _f(path):
    return {"src": "folder", "path": path}


def _s(path):
    return {"src": "shared", "path": path}


def _paths(items):
    return [i.get("path") or f"<{i.get('role')}>" for i in items]


class MediaPlanTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.shared = {}
        for key in ("提示图", "售前须知", "洗护方式"):
            p = self.root / f"{key}.jpg"
            p.write_bytes(b"x")
            self.shared[key] = str(p)
        self.images = {
            "主图": ["主图/logo.jpg"],
            "模特尺码图": ["模特尺码图/size.jpg"],
            "细节图": ["细节图/d1.jpg", "细节图/d2.jpg"],
            "材质图": [],
            "水洗标": [],
            "白底图": ["白底图/white.jpg"],
            "主图3x4": ["主图3x4/logo.jpg"],
        }

    def _plan(self, images=None):
        return plan_media(self.images if images is None else images, [], self.shared)

    def test_detail_follows_new_7_step_order(self):
        plan = self._plan()
        self.assertEqual(
            _paths(plan["detail"]),
            ["模特尺码图/size.jpg", "主图/logo.jpg", self.shared["提示图"],
             "细节图/d1.jpg", "细节图/d2.jpg", "<售后图>",
             self.shared["售前须知"], self.shared["洗护方式"]],
        )
        marker = plan["detail"][5]
        self.assertEqual(marker["by_field"], "包邮")
        self.assertEqual(marker["map"]["包邮"], "有运费险.jpg")
        self.assertEqual(plan["white_bg"], [_f("白底图/white.jpg")])
        self.assertEqual(plan["main_3_4"], [_f("主图3x4/logo.jpg")])
        self.assertEqual(plan["skipped"], [])

    def test_missing_main_3_4_skipped(self):
        # 3:4 成品不再由平台智能裁剪生成，缺图只记跳过，不塞占位
        self.images["主图3x4"] = []
        self.images["细节图3x4"] = ["细节图3x4/d3.jpg"]
        self.images["模特尺码图3x4"] = ["模特尺码图3x4/m3.jpg"]
        plan = self._plan()
        self.assertEqual(plan["main_3_4"], [])
        self.assertEqual(plan["skipped"], ["主图3:4"])

    def test_single_main_3_4_filled_from_detail_and_model_3x4(self):
        self.images["细节图3x4"] = ["细节图3x4/d3.jpg"]
        self.images["模特尺码图3x4"] = ["模特尺码图3x4/m3.jpg"]
        plan = self._plan()
        self.assertEqual(_paths(plan["main_3_4"]),
                         ["主图3x4/logo.jpg", "细节图3x4/d3.jpg", "模特尺码图3x4/m3.jpg"])
        self.assertEqual(plan["skipped"], [])

    def test_single_main_3_4_fills_only_available_extras(self):
        self.images["细节图3x4"] = ["细节图3x4/d3.jpg"]
        self.images["模特尺码图3x4"] = []
        plan = self._plan()
        self.assertEqual(_paths(plan["main_3_4"]), ["主图3x4/logo.jpg", "细节图3x4/d3.jpg"])

    def test_two_main_3_4_not_supplemented(self):
        self.images["主图3x4"] = ["主图3x4/a.jpg", "主图3x4/b.jpg"]
        self.images["细节图3x4"] = ["细节图3x4/d3.jpg"]
        plan = self._plan()
        self.assertEqual(_paths(plan["main_3_4"]), ["主图3x4/a.jpg", "主图3x4/b.jpg"])

    def test_missing_model_size_skipped(self):
        self.images["模特尺码图"] = []
        plan = self._plan()
        self.assertEqual(plan["skipped"], ["模特尺码图"])
        self.assertEqual(_paths(plan["detail"])[:2], ["主图/logo.jpg", self.shared["提示图"]])
        self.assertEqual(_paths(plan["main"]), ["主图/logo.jpg", "细节图/d1.jpg"])

    def test_missing_white_bg_is_warning_only(self):
        self.images["白底图"] = []
        plan = self._plan()
        self.assertEqual(plan["skipped"], ["白底图"])
        self.assertEqual(plan["white_bg"], [])

    def test_white_bg_kept_to_one(self):
        self.images["白底图"] = ["白底图/a.jpg", "白底图/b.jpg"]
        plan = self._plan()
        self.assertEqual(plan["white_bg"], [_f("白底图/a.jpg")])

    def test_missing_shared_file_skipped(self):
        self.shared["洗护方式"] = str(self.root / "nope.jpg")
        self.shared["售前须知"] = None
        plan = self._plan()
        self.assertEqual(plan["skipped"], ["售前须知", "洗护方式"])
        self.assertEqual(_paths(plan["detail"])[-1], "<售后图>")

    def test_main_capped_at_5(self):
        self.images["主图"] = [f"主图/{i}.jpg" for i in range(5)]
        plan = self._plan()
        self.assertEqual(_paths(plan["main"]), [f"主图/{i}.jpg" for i in range(5)])
        self.images["主图"] = [f"主图/{i}.jpg" for i in range(4)]
        plan = self._plan()
        self.assertEqual(len(plan["main"]), 5)
        self.assertEqual(_paths(plan["main"])[-1], "细节图/d1.jpg")

    def test_care_uses_fallback_roots_and_reports_missing_items(self):
        common = self.root / "common" / "养护图"
        shared_care = self.root / "shared" / "养护图"
        common.mkdir(parents=True)
        shared_care.mkdir(parents=True)
        cover, wool = "1 养护图 首页.jpg", "羊毛养护图.jpg"
        (common / cover).write_bytes(b"x")
        (shared_care / wool).write_bytes(b"x")
        plan = plan_media(self.images, [cover, wool], self.shared,
                          care_roots=[common, shared_care])
        self.assertEqual(_paths(plan["care"]), [str(common / cover), str(shared_care / wool)])
        self.assertEqual(plan["skipped"], [])

    def test_care_partial_missing_records_the_missing_file(self):
        common = self.root / "common" / "养护图"
        shared_care = self.root / "shared" / "养护图"
        common.mkdir(parents=True)
        shared_care.mkdir(parents=True)
        cover, wool = "1 养护图 首页.jpg", "羊毛养护图.jpg"
        (shared_care / wool).write_bytes(b"x")
        plan = plan_media(self.images, [cover, wool], self.shared,
                          care_roots=[common, shared_care])
        self.assertEqual(_paths(plan["care"]), [str(shared_care / wool)])
        self.assertEqual(plan["skipped"], [f"养护图:{cover}"])

    def test_care_missing_in_both_roots_is_skipped_not_substituted(self):
        common = self.root / "common" / "养护图"
        shared_care = self.root / "shared" / "养护图"
        common.mkdir(parents=True)
        shared_care.mkdir(parents=True)
        (common / "其他养护图.jpg").write_bytes(b"x")
        cover, wool = "1 养护图 首页.jpg", "羊毛养护图.jpg"
        plan = plan_media(self.images, [cover, wool], self.shared,
                          care_roots=[common, shared_care])
        self.assertEqual(plan["care"], [])
        self.assertEqual(plan["skipped"], [f"养护图:{cover}", f"养护图:{wool}"])

    def test_care_root_compat_single_dir(self):
        root = self.root / "养护图"
        root.mkdir()
        (root / "羊毛养护图.jpg").write_bytes(b"x")
        plan = plan_media(self.images, ["羊毛养护图.jpg", "羽绒养护图.jpg"], self.shared,
                          care_root=root)
        self.assertEqual(_paths(plan["care"]), [str(root / "羊毛养护图.jpg")])
        self.assertEqual(plan["skipped"], ["养护图:羽绒养护图.jpg"])


class SpecByColorTest(unittest.TestCase):
    def test_spec_image_matches_each_color(self):
        files = ["/x/规格图/蓝色-正面.jpg", "/x/规格图/黑色-正面.jpg"]
        mapping, gaps = match_spec_by_color(files, ["蓝色", "黑色"])
        self.assertEqual(mapping["蓝色"], files[0])
        self.assertEqual(mapping["黑色"], files[1])
        self.assertEqual(gaps, [])

    def test_spec_image_missing_color_reported(self):
        mapping, gaps = match_spec_by_color(["/x/规格图/蓝色.jpg"], ["蓝色", "米白"])
        self.assertEqual(gaps, ["米白"])

    def test_spec_image_ambiguous_match_is_gap(self):
        files = ["/x/规格图/深蓝色.jpg", "/x/规格图/浅蓝色.jpg"]
        mapping, gaps = match_spec_by_color(files, ["蓝色"])
        self.assertEqual(mapping, {})
        self.assertEqual(gaps, ["蓝色"])

    def test_white_does_not_match_off_white(self):
        # 「米白色-正面.jpg」不能当「白色」的规格图，宁可记缺口
        mapping, gaps = match_spec_by_color(["/x/规格图/米白色-正面.jpg"], ["白色"])
        self.assertEqual(mapping, {})
        self.assertEqual(gaps, ["白色"])

    def test_combo_color_matches_color_directory(self):
        files = ["/x/规格图/黑色／杏色/规格图.jpg", "/x/规格图/蓝色.jpg"]
        mapping, gaps = match_spec_by_color(files, ["黑色/杏色", "蓝色"])
        self.assertEqual(mapping["黑色/杏色"], files[0])
        self.assertEqual(mapping["蓝色"], files[1])
        self.assertEqual(gaps, [])

    def test_combo_color_matches_flat_file_with_separator_variants(self):
        files = ["/x/规格图/黑色-杏色.jpg"]
        mapping, gaps = match_spec_by_color(files, ["黑色/杏色"])
        self.assertEqual(mapping["黑色/杏色"], files[0])
        self.assertEqual(gaps, [])

    def test_combo_color_ambiguous_is_gap(self):
        files = ["/x/规格图/黑色_杏色.jpg", "/x/规格图/黑色-杏色.jpg"]
        mapping, gaps = match_spec_by_color(files, ["黑色/杏色"])
        self.assertEqual(mapping, {})
        self.assertEqual(gaps, ["黑色/杏色"])

    def test_plan_media_maps_spec_images_by_color(self):
        images = {"规格图": ["规格图/蓝色-正面.jpg", "规格图/黑色-正面.jpg"]}
        plan = plan_media(images, [], {}, colors=["蓝色", "黑色", "米白"])
        self.assertEqual(plan["spec_by_color"]["蓝色"], "规格图/蓝色-正面.jpg")
        self.assertEqual(plan["spec_by_color"]["黑色"], "规格图/黑色-正面.jpg")
        self.assertIn("规格图:米白", plan["skipped"])


if __name__ == "__main__":
    unittest.main()
