import contextlib
import importlib
import io
import json
import tempfile
import unittest
from pathlib import Path

import openpyxl
from PIL import Image


def cli(name, args, **kw):
    mod = importlib.import_module(f"cli.{name}")
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = mod.main(args, **kw)
    text = out.getvalue().strip()
    return code, (json.loads(text) if text else None), err.getvalue()


def make_xlsx(folder: Path, style="wt1", colors=("蓝色",)):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(["款式编码", "商品编码", "颜色", "规格", "商品名称", "面料成分", "分类"])
    i = 0
    for c in colors:
        for s in ("XS", "S"):
            ws.append([style if i == 0 else None, f"0{style}{i}", c, s,
                       "卫衣" if i == 0 else None, "面料:100%棉" if i == 0 else None,
                       "卫衣" if i == 0 else None])
            i += 1
    wb.save(folder / "01_原始资料" / "商品资料.xlsx")


def make_jpg(path: Path, size=(400, 300), color=(120, 150, 200)):
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", size, color).save(path, "JPEG")


class RawFolderCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name) / "wt1"
        (self.root / "01_原始资料").mkdir(parents=True)
        make_xlsx(self.root)

    def raw(self, name, size=(400, 300), **kw):
        make_jpg(self.root / "01_原始资料" / name, size, **kw)

    def write_identify(self, data, name="识别清单_20261220-01.json"):
        d = self.root / "02_图片处理" / "01_识别"
        d.mkdir(parents=True, exist_ok=True)
        (d / name).write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


class PrepareRawClassifyTest(RawFolderCase):
    def test_final_not_empty_skips(self):
        self.raw("a.jpg")
        (self.root / "03_成图" / "主图").mkdir(parents=True)
        make_jpg(self.root / "03_成图" / "主图" / "01_主图.jpg", (10, 10))
        code, out, err = cli("prepare_raw_classify", ["--folder", str(self.root)])
        self.assertEqual(code, 0, err)
        self.assertFalse(out["final_empty"])
        self.assertFalse(out["need_classify"])

    def test_needs_classify_with_thumbs_colors_and_batch(self):
        self.raw("MAIN.JPG")
        self.raw("detail.jpg")
        code, out, err = cli("prepare_raw_classify", ["--folder", str(self.root),
                                                      "--batch", "20261221-01"])
        self.assertEqual(code, 0, err)
        self.assertTrue(out["final_empty"])
        self.assertTrue(out["need_classify"])
        self.assertEqual(out["batch"], "20261221-01")
        self.assertEqual(out["images"], ["detail.jpg", "MAIN.JPG"])
        self.assertEqual(out["colors"], ["蓝色"])
        self.assertEqual(out["prompt"], "references/prep/classify-raw-prompt.md")
        self.assertEqual(len(out["thumbs"]), 2)
        for item, name in zip(out["thumbs"], out["images"]):
            self.assertEqual(item["file"], name)
            self.assertTrue(Path(item["thumb"]).is_file())

    def test_reuses_covered_purposes_list(self):
        self.raw("a.jpg")
        self.raw("b.jpg")
        self.write_identify({"purposes": {"a.jpg": "main", "b.jpg": "unknown"}})
        code, out, err = cli("prepare_raw_classify", ["--folder", str(self.root)])
        self.assertEqual(code, 0, err)
        self.assertFalse(out["need_classify"])
        self.assertTrue(out["reused_identify"].endswith("识别清单_20261220-01.json"))

    def test_incomplete_or_invalid_list_needs_classify(self):
        self.raw("a.jpg")
        self.raw("b.jpg")
        self.write_identify({"purposes": {"a.jpg": "main"}})
        _, out, _ = cli("prepare_raw_classify", ["--folder", str(self.root)])
        self.assertTrue(out["need_classify"])
        self.write_identify({"purposes": {"a.jpg": "main", "b.jpg": "bad"}},
                            name="识别清单_20261220-02.json")
        _, out, _ = cli("prepare_raw_classify", ["--folder", str(self.root)])
        self.assertTrue(out["need_classify"])

    def test_reuse_ignores_stale_names_and_warns(self):
        self.raw("a.jpg")
        self.write_identify({"purposes": {"a.jpg": "main", "gone.jpg": "detail"}})
        code, out, err = cli("prepare_raw_classify", ["--folder", str(self.root)])
        self.assertEqual(code, 0, err)
        self.assertFalse(out["need_classify"])
        self.assertTrue(any("gone.jpg" in w for w in out["warnings"]))

    def test_stale_main_key_does_not_count_as_main(self):
        self.raw("a.jpg")
        self.write_identify({"purposes": {"old_main.jpg": "main", "a.jpg": "detail"}})
        code, out, err = cli("prepare_raw_classify", ["--folder", str(self.root)])
        self.assertEqual(code, 0, err)
        self.assertTrue(out["need_classify"])
        self.assertFalse(any("old_main.jpg" in w for w in out["warnings"]))

    def test_multicolor_spec_needs_colors_to_reuse(self):
        self.root.joinpath("01_原始资料", "商品资料.xlsx").unlink()
        make_xlsx(self.root, colors=("蓝色", "黑色"))
        self.raw("main.jpg")
        self.raw("s1.jpg")
        self.write_identify({"purposes": {"main.jpg": "main", "s1.jpg": "spec"}})
        _, out, _ = cli("prepare_raw_classify", ["--folder", str(self.root)])
        self.assertTrue(out["need_classify"])
        self.write_identify({"purposes": {"main.jpg": "main", "s1.jpg": "spec"},
                             "selection": {"colors": [{"name": "蓝色", "images": ["s1.jpg"]}]}},
                            name="识别清单_20261220-02.json")
        _, out, _ = cli("prepare_raw_classify", ["--folder", str(self.root)])
        self.assertFalse(out["need_classify"])


class ApplyRawClassifyTest(RawFolderCase):
    def reply(self, obj):
        p = Path(self._tmp.name) / "reply.json"
        p.write_text(json.dumps(obj, ensure_ascii=False), encoding="utf-8")
        return str(p)

    def test_apply_writes_identify_and_copies_classified(self):
        self.raw("MAIN.JPG")
        self.raw("d.jpg")
        self.raw("bad.jpg")
        reply = self.reply({"images": [{"file": "MAIN.JPG", "purpose": "main"},
                                       {"file": "d.jpg", "purpose": "detail"},
                                       {"file": "bad.jpg", "purpose": "unknown"}]})
        code, out, err = cli("apply_raw_classify", ["--folder", str(self.root),
                                                    "--reply", reply, "--batch", "20261221-01"])
        self.assertEqual(code, 0, err)
        ident = self.root / "02_图片处理" / "01_识别" / "识别清单_20261221-01.json"
        self.assertTrue(ident.is_file())
        data = json.loads(ident.read_text(encoding="utf-8"))
        self.assertEqual(data["purposes"], {"MAIN.JPG": "main", "d.jpg": "detail", "bad.jpg": "unknown"})
        self.assertEqual(data["unknown"], ["bad.jpg"])
        self.assertEqual(out["counts"], {"主图": 1, "细节图": 1, "未识别": 1})
        self.assertTrue((self.root / "02_图片处理" / "02_已分类" / "主图" / "MAIN.JPG").is_file())
        self.assertTrue((self.root / "02_图片处理" / "02_已分类" / "未识别" / "bad.jpg").is_file())
        # 跑 validate_folder 能按清单取图
        from ingest.folder import validate_folder
        r = validate_folder(str(self.root), erp_parse=lambda p, m: [{"style_code": "wt1",
                             "fields": {"面料成分": "面料:100%棉"},
                             "skus": [{"merchant_code": "1", "color": "蓝色", "size": "S"}],
                             "image_refs": []}], mapping={})
        self.assertEqual(r.images["主图"], ["01_原始资料/MAIN.JPG"])
        self.assertEqual(r.images["细节图"], ["01_原始资料/d.jpg"])

    def test_bad_reply_writes_nothing(self):
        self.raw("a.jpg")
        reply = self.reply({"images": [{"file": "a.jpg", "purpose": "detail"}]})
        code, out, err = cli("apply_raw_classify", ["--folder", str(self.root), "--reply", reply])
        self.assertNotEqual(code, 0)
        self.assertIn("主图", err)
        self.assertFalse((self.root / "02_图片处理").exists())

    def test_idempotent_copy_kept_and_spec_warnings(self):
        self.raw("main.jpg")
        self.raw("s.jpg")
        self.raw("t.jpg")
        data = {"images": [{"file": "main.jpg", "purpose": "main"},
                           {"file": "s.jpg", "purpose": "spec", "color": "蓝色"},
                           {"file": "t.jpg", "purpose": "spec", "color": "蓝色"}]}
        reply = self.reply(data)
        code, out1, err = cli("apply_raw_classify", ["--folder", str(self.root), "--reply", reply,
                                                     "--batch", "b1"])
        self.assertEqual(code, 0, err)
        self.assertEqual(out1["spec_colors"], {"s.jpg": "蓝色", "t.jpg": "蓝色"})
        code, out2, err = cli("apply_raw_classify", ["--folder", str(self.root), "--reply", reply,
                                                     "--batch", "b2"])
        self.assertEqual(code, 0, err)
        self.assertTrue(all(c["action"] == "kept" for c in json.loads(
            (self.root / "02_图片处理" / "01_识别" / "识别清单_b2.json").read_text(encoding="utf-8"))["classified"]))


class AdaptRawImagesTest(RawFolderCase):
    class FakeStore:
        def __init__(self, rows):
            self.rows = rows

        def read_skus(self, rid):
            return self.rows

    def write_identify(self, data):
        d = self.root / "02_图片处理" / "01_识别"
        d.mkdir(parents=True, exist_ok=True)
        (d / "识别清单_1.json").write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")

    def run_adapt(self, rows, identify, extra=None):
        self.write_identify(identify)
        from unittest import mock
        with mock.patch("cli.adapt_raw_images.make_store",
                        return_value=self.FakeStore(rows)):
            return cli("adapt_raw_images", ["--product", "rec1", "--folder", str(self.root),
                                            *(extra or [])])

    def test_skips_when_final_images_exist(self):
        self.raw("main.jpg")
        (self.root / "03_成图" / "主图").mkdir(parents=True)
        make_jpg(self.root / "03_成图" / "主图" / "01_主图.jpg", (10, 10))
        code, out, err = self.run_adapt([], {"purposes": {"main.jpg": "main"}})
        self.assertEqual(code, 0, err)
        self.assertFalse(out["adapted"])

    def test_requires_covered_identify_list(self):
        self.raw("main.jpg")
        (self.root / "02_图片处理").mkdir(parents=True)
        code, out, err = cli("adapt_raw_images", ["--product", "rec1", "--folder", str(self.root)])
        self.assertNotEqual(code, 0)
        self.assertIn("识别清单", err)

    def test_generates_adapted_layer_with_normalized_color_mapping(self):
        self.root.joinpath("01_原始资料", "商品资料.xlsx").unlink()
        make_xlsx(self.root, colors=("米白",))
        self.raw("main.jpg", (400, 200))
        self.raw("d.jpg", (1400, 800))
        self.raw("model.jpg", (400, 300))
        self.raw("wash.jpg", (100, 100))
        self.raw("spec.jpg", (500, 300))
        rows = [{"商品编码": "0wt10", "颜色": "米白色"}]
        code, out, err = self.run_adapt(
            rows, {"purposes": {"main.jpg": "main", "d.jpg": "detail",
                                "model.jpg": "model_size", "wash.jpg": "wash_label",
                                "spec.jpg": "spec"}, "spec_colors": {"spec.jpg": "米白"}})
        self.assertEqual(code, 0, err)
        self.assertTrue(out["adapted"])
        self.assertEqual(out["spec_by_color"],
                         {"米白色": "02_图片处理/04_加工中间/适配/规格图/米白色.jpg"})
        from ingest.folder import validate_folder
        r = validate_folder(str(self.root), erp_parse=lambda p, m: [{
            "style_code": "wt1", "fields": {"面料成分": "面料:100%棉"},
            "skus": [{"merchant_code": "0wt10", "color": "米白", "size": "S"}],
            "image_refs": []}], mapping={})
        self.assertEqual(r.images["主图"], ["02_图片处理/04_加工中间/适配/主图/01_主图.jpg"])
        self.assertEqual(r.images["细节图"], ["02_图片处理/04_加工中间/适配/细节图/01_细节图.jpg"])
        self.assertEqual(r.images["规格图"], ["02_图片处理/04_加工中间/适配/规格图/米白色.jpg"])
        self.assertEqual(r.images["模特尺码图"], ["02_图片处理/04_加工中间/适配/模特尺码图/01_模特尺码图.jpg"])
        self.assertEqual(r.images["水洗标"], ["01_原始资料/wash.jpg"])


class RawFallbackEndToEndTest(RawFolderCase):
    def test_classify_adapt_then_images_pass_check(self):
        self.raw("MAIN.JPG", (400, 200))
        self.raw("detail.jpg", (1400, 800))
        self.raw("model.jpg", (400, 300))
        self.raw("wash.jpg", (160, 120))
        # 1. prepare → reply → apply
        code, prep, err = cli("prepare_raw_classify", ["--folder", str(self.root),
                                                       "--batch", "e2e-01"])
        self.assertEqual(code, 0, err)
        self.assertTrue(prep["need_classify"])
        reply = Path(self._tmp.name) / "reply.json"
        reply.write_text(json.dumps({"images": [
            {"file": "main.jpg", "purpose": "main"},
            {"file": "DETAIL.JPG", "purpose": "detail"},
            {"file": "model.jpg", "purpose": "model_size"},
            {"file": "wash.jpg", "purpose": "wash_label"}]}), encoding="utf-8")
        code, applied, err = cli("apply_raw_classify", ["--folder", str(self.root),
                                                        "--reply", str(reply), "--batch", "e2e-01"])
        self.assertEqual(code, 0, err)
        # 2. adapt with fake store
        class FakeStore:
            def read_skus(self, rid):
                return [{"商品编码": "0wt10", "颜色": "蓝色"}]
        from unittest import mock
        with mock.patch("cli.adapt_raw_images.make_store", return_value=FakeStore()):
            code, adapted, err = cli("adapt_raw_images", ["--product", "rec1", "--folder", str(self.root)])
        self.assertEqual(code, 0, err)
        self.assertTrue(adapted["adapted"])
        self.assertIn("主图", adapted["files"])
        self.assertIn("规格图", adapted["files"])
        # 3. validate + plan_media + api_media.resolve_media + check_images（API 版 B 段预检）
        import sys
        sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "draft"))
        import api_media
        import check_images
        from core.media_plan import plan_media
        from ingest.folder import validate_folder
        fake_style = lambda p, m: [{
            "style_code": "wt1", "fields": {"面料成分": "面料:100%棉"},
            "skus": [{"merchant_code": "0wt10", "color": "蓝色", "size": "XS"},
                     {"merchant_code": "0wt11", "color": "蓝色", "size": "S"}],
            "image_refs": []}]
        images = validate_folder(str(self.root), erp_parse=fake_style, mapping={}).images
        self.assertTrue(images["主图"][0].endswith("适配/主图/01_主图.jpg"))
        plan = plan_media(images, [], {}, colors=["蓝色"])
        self.assertEqual(plan["spec_by_color"]["蓝色"],
                         "02_图片处理/04_加工中间/适配/规格图/蓝色.jpg")
        after = self.root.parent / "_通用图" / "售后图"
        after.mkdir(parents=True)
        make_jpg(after / "有运费险.jpg", (800, 800))
        resolved = api_media.resolve_media(self.root, plan, {"包邮": "包邮"}, ["蓝色"])
        self.assertTrue(all(p.endswith(".jpg") for p in resolved["main"]))
        job_images = {k: resolved[k] for k in ("main", "main_3_4", "detail", "white_bg", "spec_by_color")}
        result = check_images.check({"images": job_images, "colors": ["蓝色"]})
        self.assertTrue(result["ok"], result["issues"])


if __name__ == "__main__":
    unittest.main()
