import json
import unittest
from pathlib import Path

from core.care import main_material, pick_care_images

_ROOT = Path(__file__).resolve().parents[4]
_CARE_MAP_PATH = _ROOT / "resources" / "config" / "care-map.json"
CARE_MAP = json.loads(_CARE_MAP_PATH.read_text(encoding="utf-8"))
COVER = "1 养护图 首页.jpg"


def _sec(name, *comps):
    return {"section": name, "components": [{"name": n, "percent": p} for n, p in comps]}


class MainMaterialTest(unittest.TestCase):
    def test_highest_percent_of_shell(self):
        self.assertEqual(main_material([_sec("面料", ("棉", 44.6), ("低弹丝", 55.4))]), "低弹丝")

    def test_lining_not_counted(self):
        secs = [_sec("罗纹", ("棉", 65), ("涤纶", 35)), _sec("面料", ("羊毛", 60), ("锦纶", 40))]
        self.assertEqual(main_material(secs), "羊毛")

    def test_interlining_is_not_lining(self):
        self.assertEqual(main_material([_sec("INTERLINING", ("涤纶", 100))]), "涤纶")
        self.assertIsNone(main_material([_sec("LINING", ("涤纶", 100))]))

    def test_shell_english_and_unnamed_first(self):
        self.assertEqual(main_material([_sec("里料", ("涤纶", 100)), _sec("shell", ("羊绒", 90), ("锦纶", 10))]), "羊绒")
        self.assertEqual(main_material([_sec("A", ("棉", 30), ("涤纶", 70)), _sec("B", ("羊毛", 100))]), "涤纶")

    def test_tie_first_and_empty(self):
        self.assertEqual(main_material([_sec("面料", ("棉", 50), ("涤纶", 50))]), "棉")
        self.assertIsNone(main_material([]))
        self.assertIsNone(main_material([_sec("罗纹", ("棉", 100))]))


class PickCareImagesTest(unittest.TestCase):
    def test_wool_picks_wool_with_cover(self):
        self.assertEqual(pick_care_images("羊毛", CARE_MAP), [COVER, "羊毛养护图.jpg"])

    def test_leather_family(self):
        for m in ("头层牛皮革", "羊皮革"):
            self.assertEqual(pick_care_images(m, CARE_MAP), [COVER, "真皮养护图.jpg"], m)

    def test_fur_picks_fur(self):
        for m in ("绵羊毛皮", "羊毛皮", "貂毛"):
            self.assertEqual(pick_care_images(m, CARE_MAP), [COVER, "皮草养护图.jpg"], m)

    def test_cotton_polyester_none(self):
        secs = [_sec("面料", ("棉", 44.6), ("低弹丝", 55.4)), _sec("罗纹", ("棉", 65), ("氨纶", 35))]
        self.assertEqual(pick_care_images(main_material(secs), CARE_MAP), [])
        for m in ("棉", "涤纶", "羊绒"):
            self.assertEqual(pick_care_images(m, CARE_MAP), [], m)

    def test_none_material_empty(self):
        self.assertEqual(pick_care_images(None, CARE_MAP), [])
        self.assertEqual(pick_care_images("", CARE_MAP), [])

    def test_shipped_care_map_cover_exists(self):
        d = _ROOT / "resources" / "shared" / "养护图"
        self.assertTrue((d / CARE_MAP["cover"]).is_file(), CARE_MAP["cover"])

    def test_shipped_care_map_images_or_declared_missing(self):
        """有素材的材质图必须在；新加规则允许缺，但要在 missing_asset_policy 里说明。"""
        d = _ROOT / "resources" / "shared" / "养护图"
        missing = [r["image"] for r in CARE_MAP["rules"] if not (d / r["image"]).is_file()]
        if missing:
            self.assertIn("缺失", CARE_MAP.get("missing_asset_policy", ""), missing)


if __name__ == "__main__":
    unittest.main()
