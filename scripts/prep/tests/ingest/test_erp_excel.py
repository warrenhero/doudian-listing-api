import json
import os
import tempfile
import unittest
import warnings
from unittest import mock

from openpyxl import Workbook

from ingest import erp_excel
from ingest.erp_excel import ErpFormatError, parse_accessory_text, parse_erp_workbook, parse_fabric_text

SKILL_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "..", ".."))
MAPPING_PATH = os.path.join(SKILL_ROOT, "resources", "config", "erp-mapping.json")
REPO_ROOT = os.path.abspath(os.path.join(SKILL_ROOT, "..", "..", ".."))
CUSTOMER_DIR = os.path.join(REPO_ROOT, "docs", "客户资料")
SLIM_SAMPLE = os.path.join(CUSTOMER_DIR, "20261130", "聚水潭商品资料.xlsx")
SLIM_FABRIC = "面料:44.6%棉 55.4%低弹丝\n罗纹:65%棉30%涤纶5%氨纶"

HEADERS = ["图片", "款式编码", "商品编码", "商品名称", "面料成分", "颜色及规格", "分类"]


def load_mapping():
    with open(MAPPING_PATH, encoding="utf-8") as f:
        return json.load(f)


class ErpFixtureCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.path = os.path.join(self._tmp.name, "erp.xlsx")

    def save(self, rows, headers=HEADERS, fmt=None, merges=()):
        wb = Workbook()
        ws = wb.active
        ws.append(headers)
        for r in rows:
            ws.append(r)
        if fmt:
            for coord, f in fmt.items():
                ws[coord].number_format = f
        for m in merges:
            ws.merge_cells(m)
        wb.save(self.path)
        return self.path


class TestParse(ErpFixtureCase):
    def test_leading_zero_text_kept(self):
        self.save([[None, "S1", "00123", "裙", "100%棉", "黑色;S", "裙"]])
        res = parse_erp_workbook(self.path, load_mapping())
        self.assertEqual(res[0]["skus"][0]["merchant_code"], "00123")

    def test_leading_zero_from_number_format(self):
        self.save([[None, "S1", 123, "裙", "100%棉", "黑色;S", "裙"]], fmt={"C2": "00000"})
        res = parse_erp_workbook(self.path, load_mapping())
        self.assertEqual(res[0]["skus"][0]["merchant_code"], "00123")

    def test_blank_rows_skipped(self):
        self.save([
            [None, "S1", "A01", "裙", "100%棉", "黑色;S", "裙"],
            [None, None, None, None, None, None, None],
            [None, "S2", "B01", "裤", "100%棉", "白色;M", "裤"],
        ])
        res = parse_erp_workbook(self.path, load_mapping())
        self.assertEqual([s["style_code"] for s in res], ["S1", "S2"])
        self.assertEqual(len(res[0]["skus"]), 1)

    def test_merged_style_code_inherited(self):
        self.save([
            [None, "S1", "A01", "裙", "100%棉", "黑色;XS", "裙"],
            [None, None, "A02", None, None, "黑色;S", None],
            [None, None, "A03", None, None, "黑色;M", None],
        ], merges=["B2:B4"])
        res = parse_erp_workbook(self.path, load_mapping())
        self.assertEqual(len(res), 1)
        self.assertEqual([s["merchant_code"] for s in res[0]["skus"]], ["A01", "A02", "A03"])
        self.assertEqual([s["size"] for s in res[0]["skus"]], ["XS", "S", "M"])
        self.assertEqual(res[0]["skus"][0]["color"], "黑色")
        self.assertEqual(res[0]["fields"]["商品名称"], "裙")

    def test_missing_required_column_raises(self):
        headers = [h for h in HEADERS if h != "商品编码"]
        self.save([[None, "S1", "裙", "100%棉", "黑色;S", "裙"]], headers=headers)
        with self.assertRaises(ErpFormatError) as cm:
            parse_erp_workbook(self.path, load_mapping())
        self.assertIn("商品编码", str(cm.exception))

    def test_color_size_columns_preferred(self):
        headers = HEADERS + ["颜色", "规格"]
        self.save([[None, "S1", "A01", "裙", "x", "黑色;S", "裙", "灰色", "XL "]], headers=headers)
        sku = parse_erp_workbook(self.path, load_mapping())[0]["skus"][0]
        self.assertEqual((sku["color"], sku["size"]), ("灰色", "XL"))


class TestSheetSelection(ErpFixtureCase):
    def save_book(self, sheets):
        wb = Workbook()
        for i, (title, rows) in enumerate(sheets):
            ws = wb.active if i == 0 else wb.create_sheet()
            ws.title = title
            for row in rows:
                ws.append(row)
        wb.save(self.path)
        return self.path

    def test_active_empty_uses_unique_other_sheet_with_required_headers(self):
        self.save_book([
            ("封面", []),
            ("商品资料", [HEADERS, [None, "S1", "A01", "裙", "100%棉", "黑色;S", "裙"]]),
        ])
        res = parse_erp_workbook(self.path, load_mapping())
        self.assertEqual(len(res), 1)
        self.assertEqual(res[0]["style_code"], "S1")
        self.assertEqual(res[0]["skus"][0]["merchant_code"], "A01")

    def test_active_missing_required_column_uses_unique_candidate(self):
        self.save_book([
            ("封面", [["说明", "值"], ["x", "y"]]),
            ("商品资料", [HEADERS, [None, "S2", "A02", "裙", "100%棉", "黑色;M", "裙"]]),
        ])
        res = parse_erp_workbook(self.path, load_mapping())
        self.assertEqual(res[0]["style_code"], "S2")

    def test_multiple_candidate_sheets_raise_with_names(self):
        row = [None, "S1", "A01", "裙", "100%棉", "黑色;S", "裙"]
        self.save_book([
            ("封面", [["说明", "值"]]),
            ("商品A", [HEADERS, row]),
            ("商品B", [HEADERS, row]),
        ])
        with self.assertRaises(ErpFormatError) as ctx:
            parse_erp_workbook(self.path, load_mapping())
        msg = str(ctx.exception)
        self.assertIn("多个", msg)
        self.assertIn("唯一", msg)
        self.assertIn("商品A", msg)
        self.assertIn("商品B", msg)

    def test_no_candidate_keeps_active_missing_column_error(self):
        headers = [h for h in HEADERS if h != "商品编码"]
        self.save_book([
            ("封面", [headers, [None, "S1", "裙", "100%棉", "黑色;S", "裙"]]),
            ("其他", [["名称", "值"]]),
        ])
        with self.assertRaises(ErpFormatError) as ctx:
            parse_erp_workbook(self.path, load_mapping())
        msg = str(ctx.exception)
        self.assertIn("缺少必需列", msg)
        self.assertIn("商品编码", msg)

    def test_too_many_rows_raises(self):
        self.save([[None, "S1", "A01", "裙", "100%棉", "黑色;S", "裙"]])
        with mock.patch.object(erp_excel, "MAX_ROWS", 1):
            with self.assertRaises(ErpFormatError) as ctx:
                parse_erp_workbook(self.path, load_mapping())
        msg = str(ctx.exception)
        self.assertIn("过大", msg)
        self.assertIn("上限", msg)

    def test_too_many_columns_raises(self):
        wb = Workbook()
        ws = wb.active
        ws.append(HEADERS)
        ws.append([None, "S1", "A01", "裙", "100%棉", "黑色;S", "裙"])
        ws.cell(row=1, column=erp_excel.MAX_COLUMNS + 1, value="备注")
        wb.save(self.path)
        with self.assertRaises(ErpFormatError) as ctx:
            parse_erp_workbook(self.path, load_mapping())
        msg = str(ctx.exception)
        self.assertIn("过大", msg)
        self.assertIn("上限", msg)


class TestRealSamples(unittest.TestCase):
    @unittest.skipUnless(os.path.exists(SLIM_SAMPLE), "slim sample missing")
    def test_slim_format_parses(self):
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            res = parse_erp_workbook(SLIM_SAMPLE, load_mapping())
        self.assertEqual(len(res), 1)
        style = res[0]
        self.assertEqual(style["style_code"], "wt26101392")
        self.assertEqual([s["size"] for s in style["skus"]], ["XS", "S", "M", "L"])
        self.assertEqual(
            [s["merchant_code"] for s in style["skus"]],
            ["wt2610139201", "wt2610139202", "wt2610139203", "wt2610139204"],
        )
        self.assertEqual(style["fields"]["分类"], "外套")
        self.assertEqual(style["fields"]["面料成分"], SLIM_FABRIC)
        for absent in ("品牌", "裙型", "类目", "体重"):
            self.assertNotIn(absent, style["fields"])
        self.assertEqual(len(style["image_refs"]), 4)

    def test_real_samples_parse(self):
        import glob
        files = glob.glob(os.path.join(CUSTOMER_DIR, "聚水潭导出商品资料表_*.xlsx"))
        if not files:
            self.skipTest("no real samples")
        for f in files:
            with self.subTest(file=os.path.basename(f)):
                with warnings.catch_warnings():
                    warnings.simplefilter("ignore")
                    res = parse_erp_workbook(f, load_mapping())
                self.assertTrue(res)
                for style in res:
                    self.assertTrue(style["style_code"])
                    self.assertTrue(style["skus"])
                    for sku in style["skus"]:
                        self.assertIsInstance(sku["merchant_code"], str)


class TestFabric(unittest.TestCase):
    def test_fabric_text_split_into_sections(self):
        res = parse_fabric_text(SLIM_FABRIC)
        self.assertEqual(res, [
            {"section": "面料", "components": [
                {"name": "棉", "percent": 44.6}, {"name": "低弹丝", "percent": 55.4}]},
            {"section": "罗纹", "components": [
                {"name": "棉", "percent": 65.0}, {"name": "涤纶", "percent": 30.0},
                {"name": "氨纶", "percent": 5.0}]},
        ])

    def test_no_prefix_defaults_to_fabric_section(self):
        res = parse_fabric_text("100%涤纶")
        self.assertEqual(res, [{"section": "面料", "components": [{"name": "涤纶", "percent": 100.0}]}])

    def test_labeled_mixed_cell_splits_fabric_lining_and_accessory(self):
        text = "面料:60%棉 40%锦纶\n毛毛布:100%涤纶\n辅料:牛皮\n袋里:95%涤纶5%棉"
        self.assertEqual(parse_fabric_text(text), [
            {"section": "面料", "components": [
                {"name": "棉", "percent": 60.0}, {"name": "锦纶", "percent": 40.0}]},
            {"section": "毛毛布", "components": [{"name": "涤纶", "percent": 100.0}]},
        ])
        self.assertEqual(parse_accessory_text(text), "牛皮、涤纶、棉")

    def test_numbered_sections_map_to_fabric_and_lining(self):
        res = parse_fabric_text("1.100%人丝\n2.蕾丝 70%棉 30%锦纶")
        self.assertEqual(res, [
            {"section": "面料", "components": [{"name": "人丝", "percent": 100.0}]},
            {"section": "里料", "components": [
                {"name": "棉", "percent": 70.0}, {"name": "锦纶", "percent": 30.0}]},
        ])

    def test_unlabeled_mixed_splits_at_cumulative_hundred(self):
        res = parse_fabric_text("44.6%棉55.4%低弹丝65%棉30%涤纶5%氨纶")
        self.assertEqual(res, [
            {"section": "面料", "components": [
                {"name": "棉", "percent": 44.6}, {"name": "低弹丝", "percent": 55.4}]},
            {"section": "里料", "components": [
                {"name": "棉", "percent": 65.0}, {"name": "涤纶", "percent": 30.0},
                {"name": "氨纶", "percent": 5.0}]},
        ])

    def test_name_only_section_is_hundred_percent(self):
        res = parse_fabric_text("羊皮革")
        self.assertEqual(res, [{"section": "面料", "components": [{"name": "羊皮革", "percent": 100.0}]}])


if __name__ == "__main__":
    unittest.main()
