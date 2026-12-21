import tempfile
import unittest
from pathlib import Path

from PIL import Image

from core.raw_adapt import adapt_folder, detail_fit, detail_square, safe_color, square_center


def make_img(path: Path, size, painter=None, color=(100, 100, 100)):
    path.parent.mkdir(parents=True, exist_ok=True)
    im = Image.new("RGB", size, color)
    if painter:
        painter(im)
    im.save(path, "JPEG", quality=95)


class ImageOpsTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)

    def test_square_center_crops_center_to_1200(self):
        src = self.tmp / "src.jpg"

        def bands(im):
            w, h = im.size
            for x in range(w):
                color = (220, 30, 30) if x < 100 else ((30, 200, 30) if x < 300 else (30, 30, 220))
                for y in range(h):
                    im.putpixel((x, y), color)
        make_img(src, (400, 200), bands)
        dst = self.tmp / "out.jpg"
        self.assertEqual(square_center(str(src), str(dst)), [1200, 1200])
        with Image.open(dst) as out:
            self.assertEqual(out.size, (1200, 1200))
            r, g, b = out.getpixel((10, 600))
            self.assertTrue(g > 150 and r < 100 and b < 100, (r, g, b))
            r, g, b = out.getpixel((1190, 600))
            self.assertTrue(g > 150 and r < 100 and b < 100, (r, g, b))

    def test_detail_fit_scales_into_platform_window(self):
        wide = self.tmp / "wide.jpg"
        make_img(wide, (1400, 800))
        out1 = self.tmp / "w.jpg"
        self.assertEqual(detail_fit(str(wide), str(out1)), [1290, 737])
        tall = self.tmp / "tall.jpg"
        make_img(tall, (400, 300))
        out2 = self.tmp / "t.jpg"
        w, h = detail_fit(str(tall), str(out2))
        self.assertTrue(620 <= w <= 1290 and h <= 2000, (w, h))

    def test_detail_square_pads_without_cropping(self):
        wide = self.tmp / "wide.jpg"
        make_img(wide, (1400, 800), color=(30, 180, 30))
        out1 = self.tmp / "ws.jpg"
        self.assertEqual(detail_square(str(wide), str(out1)), [1290, 1290])
        with Image.open(out1) as im:
            self.assertEqual(im.size, (1290, 1290))
            self.assertTrue(im.getpixel((645, 5))[0] > 230)   # 上下留白
            self.assertTrue(im.getpixel((645, 645))[1] > 150)  # 内容完整保留
        tall = self.tmp / "tall.jpg"
        make_img(tall, (1080, 1920), color=(30, 180, 30))
        out2 = self.tmp / "ts.jpg"
        self.assertEqual(detail_square(str(tall), str(out2)), [1290, 1290])
        with Image.open(out2) as im:
            self.assertTrue(im.getpixel((5, 645))[0] > 230)    # 左右留白
            self.assertTrue(im.getpixel((645, 645))[1] > 150)
        small = self.tmp / "small.jpg"
        make_img(small, (400, 300), color=(30, 180, 30))
        out3 = self.tmp / "ss.jpg"
        self.assertEqual(detail_square(str(small), str(out3)), [620, 620])

    def test_safe_color(self):
        self.assertEqual(safe_color("黑色/杏色"), "黑色-杏色")
        self.assertEqual(safe_color("黑色／杏色"), "黑色-杏色")
        self.assertEqual(safe_color("蓝色"), "蓝色")


class AdaptFolderTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.folder = Path(self._tmp.name) / "wt1"
        self.raw = self.folder / "01_原始资料"
        self.out = self.folder / "02_图片处理" / "04_加工中间" / "适配"
        for n, size in (("main.jpg", (400, 200)), ("d1.jpg", (1400, 800)),
                        ("model.jpg", (400, 300)), ("wash.jpg", (300, 300)),
                        ("unknown.jpg", (300, 300))):
            make_img(self.raw / n, size)

    def run_adapt(self, purposes, colors=("蓝色",), spec_colors=None, raw_to_base=None):
        return adapt_folder(
            folder=str(self.folder), raw_dir=str(self.raw), purposes=purposes,
            spec_colors=spec_colors or {}, colors=list(colors),
            raw_to_base=raw_to_base or {}, out_dir=str(self.out))

    def test_single_color_plan_fallback_spec_and_manifest(self):
        res = self.run_adapt({"main.jpg": "主图", "d1.jpg": "细节图",
                              "model.jpg": "模特尺码图", "wash.jpg": "水洗标",
                              "unknown.jpg": ""})
        self.assertEqual(res["files"]["主图"], ["02_图片处理/04_加工中间/适配/主图/01_主图.jpg"])
        self.assertEqual(res["files"]["细节图"], ["02_图片处理/04_加工中间/适配/细节图/01_细节图.jpg"])
        self.assertEqual(res["files"]["模特尺码图"], ["02_图片处理/04_加工中间/适配/模特尺码图/01_模特尺码图.jpg"])
        self.assertNotIn("水洗标", res["files"])
        self.assertEqual(res["spec_by_color"],
                         {"蓝色": "02_图片处理/04_加工中间/适配/规格图/蓝色.jpg"})
        ops = {i["use"] + ":" + i["operation"] for i in res["items"]}
        self.assertIn("规格图:main_fallback", ops)
        self.assertTrue((self.out / "适配清单.json").is_file())
        self.assertFalse((self.folder / "03_成图").exists())

    def test_multi_color_spec_mapping_missing_warning_and_combo_name(self):
        make_img(self.raw / "spec_black.jpg", (500, 300))
        res = self.run_adapt(
            {"main.jpg": "主图", "spec_black.jpg": "规格图"},
            colors=("黑色", "杏色"), spec_colors={"spec_black.jpg": "黑色"},
            raw_to_base={"黑色": "黑色", "杏色": "杏色"})
        self.assertEqual(res["spec_by_color"], {"黑色": "02_图片处理/04_加工中间/适配/规格图/黑色.jpg"})
        self.assertTrue(any("规格图缺 杏色" in w for w in res["warnings"]))
        res2 = self.run_adapt(
            {"main.jpg": "主图", "spec_black.jpg": "规格图"},
            colors=("黑色/杏色",), spec_colors={"spec_black.jpg": "黑色"},
            raw_to_base={"黑色": "黑色/杏色"})
        self.assertEqual(res2["spec_by_color"],
                         {"黑色/杏色": "02_图片处理/04_加工中间/适配/规格图/黑色-杏色.jpg"})

    def test_idempotent_kept_on_rerun_and_cleanup_stale(self):
        purposes = {"main.jpg": "主图", "d1.jpg": "细节图"}
        first = self.run_adapt(purposes)
        self.assertTrue(all(i["action"] == "generated" for i in first["items"]))
        second = self.run_adapt(purposes)
        self.assertTrue(all(i["action"] == "kept" for i in second["items"]))
        stale = self.out / "主图" / "99_旧图.jpg"
        stale.write_bytes(b"old")
        self.run_adapt(purposes)
        self.assertFalse(stale.exists())
        make_img(self.raw / "main.jpg", (400, 200), color=(10, 200, 10))
        third = self.run_adapt(purposes)
        main_item = next(i for i in third["items"] if i["use"] == "主图")
        self.assertEqual(main_item["action"], "generated")

    def test_stale_or_corrupt_first_main_still_numbers_and_falls_back(self):
        make_img(self.raw / "000_good_main.jpg", (400, 200))
        res = self.run_adapt({"000_stale.jpg": "主图", "000_good_main.jpg": "主图"})
        self.assertEqual(res["files"]["主图"], ["02_图片处理/04_加工中间/适配/主图/01_主图.jpg"])
        self.assertEqual(res["spec_by_color"], {"蓝色": "02_图片处理/04_加工中间/适配/规格图/蓝色.jpg"})
        self.assertTrue(any("000_stale.jpg" in w for w in res["warnings"]))
        (self.raw / "000_bad_main.jpg").write_bytes(b"not an image")
        res2 = self.run_adapt({"000_bad_main.jpg": "主图", "main.jpg": "主图"})
        self.assertEqual(res2["files"]["主图"], ["02_图片处理/04_加工中间/适配/主图/01_主图.jpg"])
        self.assertEqual(res2["spec_by_color"], {"蓝色": "02_图片处理/04_加工中间/适配/规格图/蓝色.jpg"})
        self.assertTrue(any("000_bad_main.jpg" in w for w in res2["warnings"]))

    def test_stale_or_corrupt_first_white_uses_next_valid(self):
        make_img(self.raw / "white_good.jpg", (400, 300))
        res = self.run_adapt({"main.jpg": "主图", "000_stale_w.jpg": "白底图", "white_good.jpg": "白底图"})
        self.assertEqual(res["files"]["白底图"], ["02_图片处理/04_加工中间/适配/白底图/白底图.jpg"])
        self.assertTrue(any("000_stale_w.jpg" in w for w in res["warnings"]))
        (self.raw / "000_bad_w.jpg").write_bytes(b"not an image")
        res2 = self.run_adapt({"main.jpg": "主图", "000_bad_w.jpg": "白底图", "white_good.jpg": "白底图"})
        self.assertEqual(res2["files"]["白底图"], ["02_图片处理/04_加工中间/适配/白底图/白底图.jpg"])
        self.assertTrue(any("000_bad_w.jpg" in w for w in res2["warnings"]))


if __name__ == "__main__":
    unittest.main()
