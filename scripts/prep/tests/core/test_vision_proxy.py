import hashlib
import os
import tempfile
import unittest
from unittest import mock

from PIL import Image

from core import vision_proxy as vp


def _img(path, size, color=(120, 90, 60), mode="RGB", exif_orientation=None):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    im = Image.effect_noise(size, 40).convert(mode) if mode == "RGB" else Image.new(mode, size, color)
    if exif_orientation:
        exif = Image.Exif()
        exif[0x0112] = exif_orientation
        im.save(path, exif=exif)
    else:
        im.save(path)
    return path


def _sha(path):
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


class SelectInputsTest(unittest.TestCase):
    def test_limits_and_order(self):
        imgs = {"主图": ["主图/1.jpg", "主图/2.jpg", "主图/3.jpg"],
                "细节图": [f"细节图/{i}.jpg" for i in range(5)],
                "材质图": ["材质图/a.jpg", "材质图/b.jpg", "材质图/c.jpg"],
                "水洗标": [f"水洗标/{i}.jpg" for i in range(5)]}
        r = vp.select_inputs(imgs)
        self.assertEqual(r["category"], ["主图/1.jpg"])
        # 2+2+2=6 超 5：细节图让出名额，材质图（判厚度）保留 2 张
        self.assertEqual(r["vision"], ["主图/1.jpg", "主图/2.jpg", "细节图/0.jpg", "材质图/a.jpg", "材质图/b.jpg"])
        self.assertEqual(len(r["washlabel"]), 3)

    def test_five_or_fewer_kept_whole(self):
        imgs = {"主图": ["m1"], "细节图": ["d1", "d2"], "材质图": ["t1", "t2"]}
        self.assertEqual(vp.select_inputs(imgs)["vision"], ["m1", "d1", "d2", "t1", "t2"])

    def test_missing_dirs(self):
        r = vp.select_inputs({})
        self.assertEqual(r, {"category": [], "washlabel": [], "vision": []})


class BuildProxyTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = self._tmp.name
        self.out = os.path.join(self.root, "out")

    def test_big_image_resized_and_original_untouched(self):
        src = _img(os.path.join(self.root, "主图", "a.jpg"), (3200, 2000))
        before = _sha(src)
        r = vp.build_proxy(src, self.out, "主图")
        self.assertEqual(max(r["size"]), 1600)
        self.assertEqual(r["size"], [1600, 1000])
        self.assertTrue(os.path.isfile(r["proxy"]))
        self.assertNotEqual(r["proxy"], src)
        self.assertEqual(_sha(src), before)
        self.assertFalse(r["cached"])

    def test_material_and_washlabel_wider_than_main(self):
        a = _img(os.path.join(self.root, "材质图", "a.jpg"), (4000, 3000))
        b = _img(os.path.join(self.root, "水洗标", "b.jpg"), (4032, 3024))
        self.assertEqual(max(vp.build_proxy(a, self.out, "材质图")["size"]), 2048)
        self.assertEqual(max(vp.build_proxy(b, self.out, "水洗标")["size"]), 2560)

    def test_no_upscale(self):
        src = _img(os.path.join(self.root, "细节图", "s.png"), (800, 600))
        r = vp.build_proxy(src, self.out, "细节图")
        self.assertEqual(r["size"], [800, 600])

    def test_small_jpg_passthrough(self):
        src = os.path.join(self.root, "模特", "small.jpg")
        os.makedirs(os.path.dirname(src))
        Image.new("RGB", (600, 600), (200, 200, 200)).save(src, quality=70)
        r = vp.build_proxy(src, self.out, "主图")
        self.assertTrue(r["passthrough"])
        self.assertEqual(r["proxy"], src)

    def test_exif_rotation_applied(self):
        # 6000x4000 横存、orientation=6：转正后应为竖图
        src = _img(os.path.join(self.root, "水洗标", "r.jpg"), (3000, 2000), exif_orientation=6)
        r = vp.build_proxy(src, self.out, "水洗标")
        self.assertEqual(r["size"], [1707, 2560])  # 转正为竖图后长边=高，缩到 2560
        with Image.open(r["proxy"]) as im:
            self.assertFalse(im.getexif().get(0x0112))  # 副本不带 EXIF

    def test_png_alpha_flattened(self):
        src = os.path.join(self.root, "细节图", "t.png")
        os.makedirs(os.path.dirname(src))
        Image.new("RGBA", (3000, 2000), (255, 0, 0, 0)).save(src)
        r = vp.build_proxy(src, self.out, "细节图")
        with Image.open(r["proxy"]) as im:
            self.assertEqual(im.mode, "RGB")
            self.assertEqual(im.getpixel((10, 10)), (255, 255, 255))

    def test_cache_hit_and_invalidated_on_change(self):
        src = _img(os.path.join(self.root, "主图", "a.jpg"), (3200, 2000))
        r1 = vp.build_proxy(src, self.out, "主图")
        r2 = vp.build_proxy(src, self.out, "主图")
        self.assertTrue(r2["cached"])
        self.assertEqual(r1["proxy"], r2["proxy"])
        _img(src, (3300, 2000))  # 内容变了 -> sha 变 -> 重新生成
        r3 = vp.build_proxy(src, self.out, "主图")
        self.assertFalse(r3["cached"])
        self.assertNotEqual(r3["proxy"], r1["proxy"])

    def test_tier_downgrade_is_smaller_and_separate_file(self):
        src = _img(os.path.join(self.root, "材质图", "a.jpg"), (4000, 3000))
        t0 = vp.build_proxy(src, self.out, "材质图", tier=0)
        t1 = vp.build_proxy(src, self.out, "材质图", tier=1)
        self.assertEqual(max(t1["size"]), int(2048 * 0.75))
        self.assertNotEqual(t0["proxy"], t1["proxy"])
        self.assertLess(t1["bytes"], t0["bytes"])

    def test_quality_drops_before_size_when_over_cap(self):
        src = _img(os.path.join(self.root, "主图", "n.jpg"), (3200, 2000))
        with mock.patch.dict(vp.SPECS, {"主图": (1600, 85, 1)}):  # 上限不可能达到 -> 降到最低质量仍保尺寸
            r = vp.build_proxy(src, self.out, "主图")
        self.assertEqual(r["size"], [1600, 1000])


if __name__ == "__main__":
    unittest.main()
