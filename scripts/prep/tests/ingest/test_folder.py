import json
import os
import tempfile
import unittest

from ingest.folder import FolderReport, validate_folder

CODE = "wt26101392"


def style(code=CODE, sizes=("XS", "S", "M", "L"), fabric="面料:100%棉", image_refs=()):
    return {
        "style_code": code,
        "fields": {"面料成分": fabric} if fabric else {},
        "skus": [{"merchant_code": f"{code}{s}", "color": "黑", "size": s} for s in sizes],
        "image_refs": list(image_refs),
    }


def fake_parse(styles):
    return lambda path, mapping: styles


class FolderCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = os.path.join(self._tmp.name, CODE)
        os.makedirs(self.root)

    def touch(self, rel):
        p = os.path.join(self.root, *rel.split("/"))
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "wb") as f:
            f.write(b"x")

    def full(self):
        self.touch("商品资料.xlsx")
        self.touch("主图/a.jpg")
        self.touch("模特尺码图/m.png")
        self.touch("细节图/b.jpg")
        self.touch("水洗标/w.jpg")

    def run_validate(self, styles=None, **kw):
        styles = [style()] if styles is None else styles
        return validate_folder(self.root, erp_parse=fake_parse(styles), mapping={}, **kw)


class ValidateFolderTest(FolderCase):
    def test_valid_folder_ok(self):
        self.full()
        for n in ("10.jpg", "2.jpg", "_DSC0197.JPG", "_DSC0196.JPG"):
            self.touch(f"细节图/{n}")
        r = self.run_validate()
        self.assertIsInstance(r, FolderReport)
        self.assertTrue(r.ok, r.blocks)
        self.assertEqual(r.style_code, CODE)
        self.assertTrue(r.erp_path.endswith("商品资料.xlsx"))
        d = r.images["细节图"]
        self.assertLess(d.index("细节图/2.jpg"), d.index("细节图/10.jpg"))
        self.assertLess(d.index("细节图/_DSC0196.JPG"), d.index("细节图/_DSC0197.JPG"))
        self.assertEqual(set(r.images), {"主图", "主图3x4", "白底图", "细节图", "细节图3x4",
                                         "模特尺码图", "模特尺码图3x4", "规格图", "水洗标", "材质图"})
        self.assertEqual(r.images["材质图"], [])

    def test_two_xlsx_blocks(self):
        self.full()
        self.touch("另一个.xlsx")
        r = self.run_validate()
        self.assertFalse(r.ok)
        self.assertTrue(any("xlsx" in b for b in r.blocks))

    def test_no_xlsx_blocks(self):
        self.full()
        os.remove(os.path.join(self.root, "商品资料.xlsx"))
        self.touch("~$商品资料.xlsx")  # 锁文件不计
        r = self.run_validate()
        self.assertFalse(r.ok)
        self.assertIsNone(r.erp_path)

    def test_two_style_codes_blocks(self):
        self.full()
        r = self.run_validate([style(), style("wt999")])
        self.assertFalse(r.ok)
        self.assertTrue(any("款式编码" in b for b in r.blocks))

    def test_sizes_follow_erp_rows_without_four_tier_default(self):
        self.full()
        for sizes in (("S", "M", "L"), ("XS", "S", "M", "XL"), ("均码",)):
            r = self.run_validate([style(sizes=sizes)])
            self.assertTrue(r.ok, (sizes, r.blocks))

    def test_same_size_across_colors_is_not_a_duplicate(self):
        self.full()
        multi = style()
        multi["skus"] = [{"merchant_code": f"{c}{s}", "color": c, "size": s}
                         for c in ("黑", "白") for s in ("S", "M")]
        r = self.run_validate([multi])
        self.assertTrue(r.ok, r.blocks)
        self.assertFalse(any("重复" in w for w in r.warnings))

    def test_duplicate_size_within_same_color_warns(self):
        self.full()
        dup = style()
        dup["skus"].append({"merchant_code": "dup01", "color": "黑", "size": "s"})
        r = self.run_validate([dup])
        self.assertTrue(r.ok, r.blocks)
        self.assertTrue(any("重复" in w for w in r.warnings))

    def test_no_size_rows_blocks(self):
        self.full()
        r = self.run_validate([style(sizes=())])
        self.assertFalse(r.ok)
        self.assertTrue(any("尺码" in b for b in r.blocks))

    def test_size_case_insensitive(self):
        self.full()
        r = self.run_validate([style(sizes=("xs", "s", "m", "l"))])
        self.assertTrue(r.ok, r.blocks)

    def test_empty_main_uses_erp_images(self):
        self.full()
        os.remove(os.path.join(self.root, "主图", "a.jpg"))
        r = self.run_validate([style(image_refs=["row2:image1"])])
        self.assertTrue(r.ok, r.blocks)
        self.assertTrue(any("使用 ERP 图片" in w for w in r.warnings))
        r = self.run_validate()
        self.assertFalse(r.ok)

    def test_no_washlabel_warns_only_when_erp_has_fabric(self):
        self.full()
        os.remove(os.path.join(self.root, "水洗标", "w.jpg"))
        r = self.run_validate()
        self.assertTrue(r.ok, r.blocks)
        self.assertTrue(any("水洗标" in w for w in r.warnings))
        r = self.run_validate([style(fabric=None)])
        self.assertFalse(r.ok)

    def test_no_detail_images_skips(self):
        self.full()
        os.remove(os.path.join(self.root, "细节图", "b.jpg"))
        r = self.run_validate()
        self.assertTrue(r.ok, r.blocks)
        self.assertTrue(any("细节图" in w for w in r.warnings))

    def test_ignored_files(self):
        self.full()
        self.touch("细节图/x.psd")
        self.touch("细节图/Thumbs.db")
        self.touch("细节图/.DS_Store")
        r = self.run_validate()
        self.assertEqual(r.images["细节图"], ["细节图/b.jpg"])
        self.assertTrue(any("x.psd" in w for w in r.warnings))
        self.assertFalse(any("Thumbs.db" in w or ".DS_Store" in w for w in r.warnings))

    def test_underscore_photo_names_kept(self):
        self.full()
        self.touch("细节图/_DSC0196.JPG")
        r = self.run_validate()
        self.assertIn("细节图/_DSC0196.JPG", r.images["细节图"])

    def test_nested_subfolder_ignored_with_warning(self):
        self.full()
        self.touch("细节图/sub/deep.jpg")
        r = self.run_validate()
        self.assertEqual(r.images["细节图"], ["细节图/b.jpg"])
        self.assertTrue(any("sub" in w for w in r.warnings))

    def test_folder_name_mismatch_warns(self):
        self.full()
        r = self.run_validate([style("other01")])
        self.assertTrue(r.ok, r.blocks)
        self.assertEqual(r.style_code, "other01")
        self.assertTrue(any("other01" in w for w in r.warnings))


class NewLayoutTest(FolderCase):
    """新结构：01_原始资料 平铺 + 03_成图 优先 + 识别清单回退。"""

    def base(self):
        self.touch("01_原始资料/商品资料.xlsx")

    def test_spec_color_subfolder_collected(self):
        # 颜色名含 / 时按生图约定放颜色目录：03_成图/规格图/<颜色>/<图>.jpg
        self.base()
        self.touch("01_原始资料/水洗标_1.jpg")
        self.touch("03_成图/主图/01_主图.jpg")
        self.touch("03_成图/细节图/01_细节.jpg")
        self.touch("03_成图/模特尺码图/尺码图.jpg")
        self.touch("03_成图/规格图/黑色／杏色/规格图.jpg")
        r = self.run_validate()
        self.assertIn("03_成图/规格图/黑色／杏色/规格图.jpg", r.images["规格图"])

    def test_final_dir_preferred_and_raw_only_uses_raw(self):
        self.base()
        self.touch("01_原始资料/_DSC0189.JPG")
        self.touch("01_原始资料/水洗标_1.jpg")
        self.touch("01_原始资料/面料细节.jpg")
        self.touch("03_成图/主图/01_主图.jpg")
        self.touch("03_成图/细节图/01_细节.jpg")
        self.touch("03_成图/白底图/白底图.jpg")
        self.touch("03_成图/模特尺码图/尺码图.jpg")
        r = self.run_validate()
        self.assertTrue(r.ok, r.blocks)
        self.assertEqual(r.images["主图"], ["03_成图/主图/01_主图.jpg"])
        self.assertEqual(r.images["细节图"], ["03_成图/细节图/01_细节.jpg"])
        self.assertEqual(r.images["白底图"], ["03_成图/白底图/白底图.jpg"])
        self.assertEqual(r.images["模特尺码图"], ["03_成图/模特尺码图/尺码图.jpg"])
        self.assertEqual(r.images["水洗标"], ["01_原始资料/水洗标_1.jpg"])
        self.assertEqual(r.images["材质图"], ["01_原始资料/面料细节.jpg"])

    def test_fallback_to_raw_by_filename(self):
        self.base()
        self.touch("01_原始资料/白底图.jpg")
        self.touch("01_原始资料/细节图_1.jpg")
        self.touch("01_原始资料/水洗标_1.jpg")
        r = self.run_validate()
        self.assertEqual(r.images["白底图"], ["01_原始资料/白底图.jpg"])
        self.assertEqual(r.images["细节图"], ["01_原始资料/细节图_1.jpg"])
        self.assertEqual(r.images["水洗标"], ["01_原始资料/水洗标_1.jpg"])

    def test_identify_list_wins_over_filename(self):
        self.base()
        self.touch("01_原始资料/IMG_001.jpg")
        rel = "02_图片处理/01_识别/识别清单_20261203-01.json"
        self.touch(rel)
        with open(os.path.join(self.root, *rel.split("/")), "w", encoding="utf-8") as f:
            json.dump({"items": [{"file": "IMG_001.jpg", "usage": "白底图"}]}, f)
        r = self.run_validate()
        self.assertEqual(r.images["白底图"], ["01_原始资料/IMG_001.jpg"])

    def test_unclassified_raw_warns(self):
        self.base()
        self.touch("01_原始资料/_DSC0001.JPG")
        r = self.run_validate()
        self.assertTrue(any("未识别用途" in w for w in r.warnings))
        self.assertEqual(r.images["主图"], ["01_原始资料/_DSC0001.JPG"])

    def test_final_use_not_backfilled_from_raw(self):
        self.base()
        self.touch("01_原始资料/_DSC0001.JPG")
        self.touch("03_成图/主图/01_主图.jpg")
        r = self.run_validate()
        self.assertEqual(r.images["主图"], ["03_成图/主图/01_主图.jpg"])

    def test_main_3_4_only_from_final_dir(self):
        # 3:4 是从主图裁出的派生用途：只取 03_成图/主图3x4/，识别清单标了也不收原图
        self.base()
        self.touch("01_原始资料/_DSC0001.JPG")
        self.touch("03_成图/主图3x4/01_主图.jpg")
        rel = "02_图片处理/01_识别/识别清单_20261204-01.json"
        self.touch(rel)
        with open(os.path.join(self.root, *rel.split("/")), "w", encoding="utf-8") as f:
            json.dump({"items": [{"file": "_DSC0001.JPG", "usage": "主图3x4"}]}, f)
        r = self.run_validate()
        self.assertEqual(r.images["主图3x4"], ["03_成图/主图3x4/01_主图.jpg"])

    def test_final_dirs_follow_rules_json(self):
        # 成图目录绑定款目录自带的 00_说明/整理规则.json，模板改名不需要改代码
        self.base()
        rel = "00_说明/整理规则.json"
        self.touch(rel)
        rules = {"targets": [{"id": "main", "final_dir": "03_成图/主图_1比1"},
                             {"id": "main_3_4", "final_dir": "03_成图/主图_竖版"}]}
        with open(os.path.join(self.root, *rel.split("/")), "w", encoding="utf-8") as f:
            json.dump(rules, f, ensure_ascii=False)
        self.touch("03_成图/主图_1比1/01_主图.jpg")
        self.touch("03_成图/主图_竖版/01_主图.jpg")
        r = self.run_validate()
        self.assertEqual(r.images["主图"], ["03_成图/主图_1比1/01_主图.jpg"])
        self.assertEqual(r.images["主图3x4"], ["03_成图/主图_竖版/01_主图.jpg"])

    def test_final_dir_outside_root_or_absolute_is_rejected(self):
        self.base()
        self.touch("00_说明/整理规则.json")
        rel = "00_说明/整理规则.json"
        outside = os.path.join(self._tmp.name, "outside")
        os.makedirs(outside)
        with open(os.path.join(outside, "01_主图.jpg"), "wb") as f:
            f.write(b"x")
        with open(os.path.join(self.root, *rel.split("/")), "w", encoding="utf-8") as f:
            json.dump({"targets": [
                {"id": "main", "final_dir": "../outside"},
                {"id": "main_3_4", "final_dir": outside},
            ]}, f, ensure_ascii=False)
        self.touch("03_成图/主图/01_主图.jpg")
        r = self.run_validate()
        self.assertEqual(r.images["主图"], ["03_成图/主图/01_主图.jpg"])
        self.assertEqual(r.images["主图3x4"], [])
        self.assertEqual(sum("final_dir" in w for w in r.warnings), 2)

    def test_final_dir_symlink_escape_is_rejected(self):
        self.base()
        rel = "00_说明/整理规则.json"
        self.touch(rel)
        outside = os.path.join(self._tmp.name, "outside-link-target")
        os.makedirs(outside, exist_ok=True)
        with open(os.path.join(outside, "01_主图.jpg"), "wb") as f:
            f.write(b"x")
        link_dir = os.path.join(self.root, "03_成图")
        os.makedirs(link_dir, exist_ok=True)
        link = os.path.join(link_dir, "link_out")
        if os.name == "nt":
            import subprocess
            proc = subprocess.run(["cmd", "/c", "mklink", "/J", link, outside],
                                  capture_output=True, text=True)
            self.assertEqual(proc.returncode, 0, proc.stderr)
        else:
            os.symlink(outside, link, target_is_directory=True)
        with open(os.path.join(self.root, *rel.split("/")), "w", encoding="utf-8") as f:
            json.dump({"targets": [{"id": "main", "final_dir": "03_成图/link_out"}]}, f,
                      ensure_ascii=False)
        self.touch("03_成图/主图/01_主图.jpg")
        r = self.run_validate()
        self.assertEqual(r.images["主图"], ["03_成图/主图/01_主图.jpg"])
        self.assertTrue(any("final_dir" in w for w in r.warnings))

    def test_broken_rules_json_falls_back_to_defaults(self):
        self.base()
        rel = "00_说明/整理规则.json"
        self.touch(rel)
        with open(os.path.join(self.root, *rel.split("/")), "w", encoding="utf-8") as f:
            f.write("{不合法")
        self.touch("03_成图/主图/01_主图.jpg")
        r = self.run_validate()
        self.assertEqual(r.images["主图"], ["03_成图/主图/01_主图.jpg"])
        self.assertTrue(any("整理规则" in w for w in r.warnings))

    def test_erp_from_processing_table_dir(self):
        # 生图 skill 把 ERP 复制到 02_图片处理/00_表格，上品 skill 直接去那里取
        self.touch("02_图片处理/00_表格/聚水潭商品资料.xlsx")
        self.touch("03_成图/主图/01_主图.jpg")
        r = self.run_validate()
        self.assertTrue(r.ok, r.blocks)
        self.assertEqual(os.path.relpath(r.erp_path, self.root).replace(os.sep, "/"),
                         "02_图片处理/00_表格/聚水潭商品资料.xlsx")

    def test_erp_prefers_processing_table_over_raw(self):
        self.touch("02_图片处理/00_表格/技能复制.xlsx")
        self.touch("01_原始资料/原始.xlsx")
        self.touch("03_成图/主图/01_主图.jpg")
        r = self.run_validate()
        self.assertTrue(r.ok, r.blocks)
        self.assertEqual(os.path.relpath(r.erp_path, self.root).replace(os.sep, "/"),
                         "02_图片处理/00_表格/技能复制.xlsx")

    def test_two_xlsx_in_processing_table_blocks(self):
        self.touch("02_图片处理/00_表格/a.xlsx")
        self.touch("02_图片处理/00_表格/b.xlsx")
        self.touch("03_成图/主图/01_主图.jpg")
        r = self.run_validate()
        self.assertFalse(r.ok)
        self.assertTrue(any("xlsx" in b for b in r.blocks))

    def test_erp_falls_back_to_raw_when_processing_dir_has_no_xlsx(self):
        self.touch("02_图片处理/00_表格/.keep")
        self.touch("01_原始资料/原始.xlsx")
        self.touch("03_成图/主图/01_主图.jpg")
        r = self.run_validate()
        self.assertTrue(r.ok, r.blocks)
        self.assertEqual(os.path.relpath(r.erp_path, self.root).replace(os.sep, "/"),
                         "01_原始资料/原始.xlsx")

    def test_erp_falls_back_to_raw_when_processing_dir_is_ambiguous(self):
        self.touch("02_图片处理/00_表格/a.xlsx")
        self.touch("02_图片处理/00_表格/b.xlsx")
        self.touch("01_原始资料/原始.xlsx")
        self.touch("03_成图/主图/01_主图.jpg")
        r = self.run_validate()
        self.assertTrue(r.ok, r.blocks)
        self.assertEqual(os.path.relpath(r.erp_path, self.root).replace(os.sep, "/"),
                         "01_原始资料/原始.xlsx")
        self.assertTrue(any("已改用" in w for w in r.warnings))

    def test_erp_missing_everywhere_reports_the_ambiguous_dir(self):
        self.touch("02_图片处理/00_表格/a.xlsx")
        self.touch("02_图片处理/00_表格/b.xlsx")
        self.touch("03_成图/主图/01_主图.jpg")
        r = self.run_validate()
        self.assertFalse(r.ok)
        self.assertTrue(any("2 个 xlsx" in b for b in r.blocks))

    def test_new_derived_and_wash_label_dirs_scanned(self):
        # 规则 2.4 的 03_成图 有 9 个目录，派生件与美化水洗标都要认
        self.base()
        self.touch("03_成图/主图/01_主图.png")
        self.touch("03_成图/主图3x4/01_主图.png")
        self.touch("03_成图/细节图/01_细节图.jpg")
        self.touch("03_成图/细节图3x4/01_细节图.jpg")
        self.touch("03_成图/模特尺码图/尺码图.jpg")
        self.touch("03_成图/模特尺码图3x4/尺码图.jpg")
        self.touch("03_成图/水洗标/01_水洗标.jpg")
        r = self.run_validate()
        self.assertTrue(r.ok, r.blocks)
        self.assertEqual(r.images["细节图3x4"], ["03_成图/细节图3x4/01_细节图.jpg"])
        self.assertEqual(r.images["模特尺码图3x4"], ["03_成图/模特尺码图3x4/尺码图.jpg"])
        self.assertEqual(r.images["水洗标"], ["03_成图/水洗标/01_水洗标.jpg"])

    def test_derived_dirs_never_backfilled_from_raw(self):
        # 细节图3x4/模特尺码图3x4 都是派生件，原始资料里同名图也不收
        self.base()
        self.touch("01_原始资料/细节图3x4_01.jpg")
        self.touch("01_原始资料/01_细节图.jpg")
        self.touch("03_成图/细节图/01_细节图.jpg")
        r = self.run_validate()
        self.assertEqual(r.images["细节图3x4"], [])
        self.assertEqual(r.images["细节图"], ["03_成图/细节图/01_细节图.jpg"])

    def test_raw_subfolder_ignored_with_warning(self):
        self.base()
        self.touch("01_原始资料/sub/deep.jpg")
        r = self.run_validate()
        self.assertEqual(r.images["主图"], [])
        self.assertTrue(any("sub" in w for w in r.warnings))


class SyntheticSampleTest(unittest.TestCase):
    """不依赖仓库外真实样例：用同结构的合成款目录跑完整校验。"""

    def test_synthetic_sample_folder(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = os.path.join(tmp, CODE)
            os.makedirs(os.path.join(root, "01_原始资料"))

            def touch(rel):
                p = os.path.join(root, *rel.split("/"))
                os.makedirs(os.path.dirname(p), exist_ok=True)
                with open(p, "wb") as f:
                    f.write(b"x")

            touch("01_原始资料/erp.xlsx")
            touch("03_成图/主图/01_主图.jpg")
            touch("03_成图/模特尺码图/尺码图.jpg")
            touch("03_成图/水洗标/01_水洗标.jpg")
            for i in range(6):
                touch(f"03_成图/细节图/0{i + 1}_细节图.jpg")
            r = validate_folder(root, erp_parse=fake_parse([style()]), mapping={})
            self.assertTrue(r.ok, r.blocks)
            self.assertEqual(len(r.images["细节图"]), 6)
            self.assertEqual(len(r.images["水洗标"]), 1)
            self.assertEqual(len(r.images["主图"]), 1)
            self.assertEqual(len(r.images["模特尺码图"]), 1)


class ErpStyleCodeTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = os.path.join(self.tmp.name, "手工夹")
        os.makedirs(os.path.join(self.root, "01_原始资料"))
        open(os.path.join(self.root, "01_原始资料", "erp.xlsx"), "wb").close()

    def test_returns_code_from_single_style_erp(self):
        from ingest.folder import erp_style_code
        self.assertEqual(erp_style_code(self.root, lambda p, m: [style("wt7")], {}), "wt7")

    def test_never_blocks_on_bad_erp(self):
        from ingest.folder import erp_style_code
        self.assertIsNone(erp_style_code(self.root, lambda p, m: [style("a"), style("b")], {}))

        def boom(p, m):
            raise ValueError("坏表")
        self.assertIsNone(erp_style_code(self.root, boom, {}))

    def test_no_erp_file_returns_none(self):
        from ingest.folder import erp_style_code
        os.remove(os.path.join(self.root, "01_原始资料", "erp.xlsx"))
        self.assertIsNone(erp_style_code(self.root, lambda p, m: [style("wt7")], {}))


class RawFallbackTest(FolderCase):
    def base(self):
        self.touch("01_原始资料/商品资料.xlsx")

    def write_identify(self, data, name="识别清单_20261221-01.json"):
        rel = f"02_图片处理/01_识别/{name}"
        self.touch(rel)
        with open(os.path.join(self.root, *rel.split("/")), "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False)

    def test_purposes_format_and_unknown_skipped(self):
        self.base()
        for n in ("MAIN.JPG", "D.JPG", "W.JPG", "BAD.JPG"):
            self.touch(f"01_原始资料/{n}")
        self.write_identify({"purposes": {"MAIN.JPG": "main", "D.JPG": "detail",
                                           "W.JPG": "wash_label", "BAD.JPG": "unknown"}})
        r = self.run_validate()
        self.assertEqual(r.images["主图"], ["01_原始资料/MAIN.JPG"])
        self.assertEqual(r.images["细节图"], ["01_原始资料/D.JPG"])
        self.assertEqual(r.images["水洗标"], ["01_原始资料/W.JPG"])
        self.assertNotIn("01_原始资料/BAD.JPG", sum(r.images.values(), []))
        self.assertTrue(any("未识别" in w for w in r.warnings))

    def test_adapted_layer_used_when_final_empty_and_final_wins(self):
        self.base()
        self.touch("01_原始资料/MAIN.JPG")
        self.touch("02_图片处理/04_加工中间/适配/主图/01_主图.jpg")
        self.write_identify({"purposes": {"MAIN.JPG": "main"}})
        r = self.run_validate()
        self.assertEqual(r.images["主图"], ["02_图片处理/04_加工中间/适配/主图/01_主图.jpg"])
        self.assertTrue(any("适配" in w for w in r.warnings))
        self.touch("03_成图/主图/01_主图.jpg")
        r2 = self.run_validate()
        self.assertEqual(r2.images["主图"], ["03_成图/主图/01_主图.jpg"])

    def test_adapted_spec_flat_files_collected(self):
        self.base()
        self.touch("02_图片处理/04_加工中间/适配/规格图/蓝色.jpg")
        self.write_identify({"purposes": {}})
        r = self.run_validate()
        self.assertEqual(r.images["规格图"], ["02_图片处理/04_加工中间/适配/规格图/蓝色.jpg"])

    def test_raw_image_purposes_and_list_raw_images(self):
        self.base()
        for n in ("A.jpg", "白底图_1.jpg", "X.jpg"):
            self.touch(f"01_原始资料/{n}")
        self.write_identify({"purposes": {"A.jpg": "main", "X.jpg": "unknown"}})
        from ingest.folder import list_raw_images, raw_image_purposes
        self.assertEqual(list_raw_images(self.root), ["A.jpg", "X.jpg", "白底图_1.jpg"])
        self.assertEqual(raw_image_purposes(self.root),
                         {"A.jpg": "主图", "X.jpg": "", "白底图_1.jpg": "白底图"})

    def test_has_final_images_and_erp_styles(self):
        from ingest.folder import erp_styles, has_final_images
        self.base()
        self.assertFalse(has_final_images(self.root))
        self.touch("03_成图/白底图/白底图.jpg")
        self.assertTrue(has_final_images(self.root))
        styles = erp_styles(self.root, lambda p, m: [style("wt7")], {})
        self.assertEqual(styles[0]["style_code"], "wt7")


if __name__ == "__main__":
    unittest.main()
