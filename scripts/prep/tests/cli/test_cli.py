import contextlib
import importlib
import io
import json
import os
import shutil
import tempfile
import unittest
from unittest import mock
from pathlib import Path

import openpyxl

from core import live_catalog
from tests.base.fake_lark import FakeLark
from tests.fake_doudian import FakeDoudian

ROOT = Path(__file__).resolve().parents[4]
CLI_DIR = ROOT / "scripts" / "prep" / "cli"
WASHLABEL = ROOT / "resources" / "examples" / "washlabel-sample.json"
SAMPLE_FABRIC = "面料:44.6%棉 55.4%低弹丝\n罗纹:65%棉30%涤纶5%氨纶"
FIELDS = "款字段表"
TOKEN = "bas_t"


class CliFake(FakeLark):
    """FakeLark + auth status / +title-resolve / +base-create（bootstrap 用）。"""

    def __init__(self):
        super().__init__()
        self.bases: dict[str, str] = {}  # title -> token

    def __call__(self, argv):
        if argv[1] == "auth":
            self.commands.append(list(argv))
            return 0, json.dumps({"identity": "user", "identities": {"user": {"status": "ok"}}}), ""
        if argv[1] == "api" and argv[3] == "authen/v1/user_info":
            self.commands.append(list(argv))
            return 0, json.dumps({"ok": True, "data": {"open_id": "ou_me", "name": "me"}}), ""
        if argv[2] == "+title-resolve":
            self.commands.append(list(argv))
            title = self._parse(argv[3:])["title"]
            items = [{"title": t, "base_token": b} for t, b in self.bases.items() if t == title]
            return 0, json.dumps({"ok": True, "data": {"items": items}}, ensure_ascii=False), ""
        if argv[2] == "+base-create":
            self.commands.append(list(argv))
            flags = self._parse(argv[3:])
            self.bases[flags["name"]] = "bas_new"
            self._table_create({"name": flags["table-name"], "fields": flags["fields"]})
            return 0, json.dumps({"ok": True, "data": {"base": {"base_token": "bas_new"}}}), ""
        if argv[2] == "+base-copy":
            self.commands.append(list(argv))
            flags = self._parse(argv[3:])
            token = f"bas_{flags['name']}"
            self.bases[flags["name"]] = token
            return 0, json.dumps({"ok": True, "data": {"base": {"base_token": token}}}), ""
        return super().__call__(argv)


def cli(name, args, fake, **kw):
    mod = importlib.import_module(f"cli.{name}")
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = mod.main(args, exec=fake, **kw)
    text = out.getvalue().strip()
    return code, (json.loads(text) if text else None), err.getvalue()


def make_folder(root, style="wt1", fabric=SAMPLE_FABRIC, category="半身裙",
                sizes=("XS", "S", "M", "L"), images=True, xlsx=True):
    folder = Path(root) / style
    folder.mkdir()
    if xlsx:
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.append(["款式编码", "商品编码", "颜色", "规格", "商品名称", "面料成分", "分类"])
        for i, s in enumerate(sizes):
            ws.append([style if i == 0 else None, f"0{style}{i}", "蓝色", s,
                       "火柴人  刺绣卫衣" if i == 0 else None, fabric if i == 0 else None,
                       category if i == 0 else None])
        wb.save(folder / "商品资料.xlsx")
    if images:
        for d, n in (("主图", "1.jpg"), ("细节图", "2.jpg"), ("水洗标", "w.jpg")):
            (folder / d).mkdir()
            (folder / d / n).write_bytes(f"{d}{n}".encode())
    return str(folder)


def write_json(root, name, obj):
    path = Path(root) / name
    path.write_text(obj if isinstance(obj, str) else json.dumps(obj, ensure_ascii=False), encoding="utf-8")
    return str(path)


def ocr(shell, rib=None):
    secs = [{"section": "SHELL / 面料", "components": [{"chinese": n, "percentage": p} for n, p in shell]}]
    if rib:
        secs.append({"section": "RIB / 罗纹", "components": [{"chinese": n, "percentage": p} for n, p in rib]})
    return {"sections": secs, "origin": {"raw_text": "MADE IN CHINA", "status": "待确认"}}


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.fake = FakeLark()
        self.doudian = FakeDoudian()
        self.live = live_catalog.LiveCatalog(cli=self.doudian, cache_dir=Path(self.tmp) / "cache")
        patcher = mock.patch.object(live_catalog, "get_catalog", return_value=self.live)
        patcher.start()
        self.addCleanup(patcher.stop)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def rows(self, table=FIELDS):
        return self.fake.rows(table) if table in self.fake.tables else []

    def field(self, key):
        found = [r for r in self.rows() if r["字段键"] == key]
        return found[0] if found else None

    def ingest(self, **kw):
        folder = make_folder(self.tmp, **kw)
        code, out, err = cli("ingest_erp", ["--base-token", TOKEN, "--folder", folder,
                                            "--shop", "店A", "--operator", "ou_1"], self.fake)
        self.assertEqual(code, 0, err)
        return folder, out["products"][0]["record_id"], out

    def creates(self):
        return len(self.fake.calls("+record-batch-create"))


class ValidateFolderTest(Base):
    def test_missing_folder_is_clean_error(self):
        code, out, err = cli("validate_folder", ["--folder", os.path.join(self.tmp, "nope")], None)
        self.assertEqual(code, 1)
        self.assertIsNone(out)
        self.assertIn("不存在", err)
        self.assertNotIn("Traceback", err)

    def test_other_entry_points_missing_path_is_clean_error(self):
        nope = os.path.join(self.tmp, "nope")
        base = ["--base-token", TOKEN, "--product", "rX"]
        cases = [("register_assets", base + ["--folder", nope]), ("plan_media", base + ["--folder", nope]),
                 ("ingest_erp", ["--base-token", TOKEN, "--folder", nope, "--shop", "店A", "--operator", "ou_1"]),
                 ("apply_ocr", base + ["--washlabel", nope + ".json"])]
        for name, args in cases:
            code, out, err = cli(name, args, self.fake)
            self.assertEqual(code, 1, name)
            self.assertNotIn("Traceback", err, name)
            self.assertTrue(err.strip(), name)

    def test_block_reported_with_nonzero_exit(self):
        folder = make_folder(self.tmp, xlsx=False)
        code, out, err = cli("validate_folder", ["--folder", folder], None)
        self.assertNotEqual(code, 0)
        self.assertFalse(out["ok"])
        self.assertIn("xlsx", err)

    def test_ok_folder(self):
        code, out, _ = cli("validate_folder", ["--folder", make_folder(self.tmp)], None)
        self.assertEqual(code, 0)
        self.assertTrue(out["ok"])
        self.assertEqual(out["style_code"], "wt1")


class IngestTest(Base):
    def test_ingest_then_batch_status(self):
        _, rid, out = self.ingest()
        self.assertEqual(out["products"], [{"record_id": rid, "style_code": "wt1"}])
        code, st, _ = cli("batch_status", ["--base-token", TOKEN, "--batch-no", "wt1"], self.fake)
        self.assertEqual(code, 0)
        self.assertEqual(st["next_step"], "run_vision")
        skus = self.fake.rows("SKU图片明细")
        self.assertEqual([s["商品编码"] for s in skus], ["0wt10", "0wt11", "0wt12", "0wt13"])
        self.assertEqual(self.field("货号")["值"], "wt1")
        self.assertEqual(self.field("面料材质")["值"], "44.6%棉 55.4%低弹丝")
        self.assertEqual(self.field("面料材质")["来源"], ["ERP"])
        self.assertEqual(json.loads(self.field("里料材质")["值"]), ["棉", "涤纶", "氨纶"])
        self.assertEqual(self.field("里料材质成分含量")["值"], "棉65% 涤纶30% 氨纶5%")
        cat = self.field("类目")
        self.assertEqual((cat["值"], cat["来源"], cat["状态"]), ("1000003347", ["ERP"], ["待确认"]))

    def test_mixed_erp_cell_splits_lining_and_accessory(self):
        text = "面料:60%棉 40%锦纶\n毛毛布:100%涤纶\n辅料:牛皮\n袋里:95%涤纶5%棉"
        _, _, _ = self.ingest(fabric=text)
        self.assertEqual(self.field("面料材质")["值"], "60%棉 40%锦纶")
        self.assertEqual(self.field("里料材质")["值"], json.dumps(["涤纶"], ensure_ascii=False))
        self.assertEqual(self.field("里料材质成分含量")["值"], "涤纶100%")
        self.assertEqual(self.field("辅料材质")["值"], "牛皮、涤纶、棉")
        self.assertEqual(self.field("辅料材质")["来源"], ["ERP"])

    def test_numbered_erp_material_cell(self):
        self.ingest(fabric="1.100%人丝\n2.蕾丝 70%棉 30%锦纶")
        self.assertEqual(self.field("面料材质")["值"], "100%人丝")
        self.assertEqual(self.field("里料材质")["值"], json.dumps(["棉", "锦纶"], ensure_ascii=False))

    def test_name_only_erp_material_is_hundred_percent(self):
        self.ingest(fabric="羊皮革")
        self.assertEqual(self.field("面料材质")["值"], "100%羊皮革")

    def test_batch_status_writes_counts_for_operator(self):
        _, rid, _ = self.ingest()
        cli("batch_status", ["--base-token", TOKEN, "--batch-no", "wt1"], self.fake)
        product = self.fake.rows("商品资料")[0]
        self.assertEqual(product["缺项数"], 2)      # 品牌、包邮 必填未填
        self.assertEqual(product["待确认数"], 1)    # 类目 待确认（不计入缺项数）
        self.assertEqual(product["执行运营"], [{"id": "ou_1"}])

    def test_batch_status_unknown_batch_starts_with_validate_folder(self):
        code, st, _ = cli("batch_status", ["--base-token", TOKEN, "--batch-no", "none"], self.fake)
        self.assertEqual((code, st["next_step"], st["gaps"]), (0, "validate_folder", []))

    def test_ingest_stores_erp_sizes_and_codes_without_four_tier_default(self):
        _, _, out = self.ingest(sizes=("S", "M", "L"))
        skus = self.fake.rows("SKU图片明细")
        self.assertEqual([(s["尺码"], s["商品编码"]) for s in skus],
                         [("S", "0wt10"), ("M", "0wt11"), ("L", "0wt12")])

    def test_default_weight_template_follows_erp_sizes(self):
        _, rid, _ = self.ingest(sizes=("S", "M", "L"))
        cli("apply_defaults", ["--base-token", TOKEN, "--product", rid], self.fake)
        self.assertEqual(sorted(json.loads(self.field("体重区间")["值"])), ["L", "M", "S"])

    def test_second_ingest_creates_nothing(self):
        folder, rid, _ = self.ingest()
        before = self.creates()
        code, out, err = cli("ingest_erp", ["--base-token", TOKEN, "--folder", folder,
                                            "--shop", "店A", "--operator", "ou_1"], self.fake)
        self.assertEqual(code, 0, err)
        self.assertEqual(out["products"][0]["record_id"], rid)
        self.assertEqual(self.creates(), before)

    def test_blocked_folder_writes_nothing(self):
        folder = make_folder(self.tmp, xlsx=False)  # 缺 ERP 表：校验不通过
        code, out, err = cli("ingest_erp", ["--base-token", TOKEN, "--folder", folder,
                                            "--shop", "店A", "--operator", "ou_1"], self.fake)
        self.assertNotEqual(code, 0)
        self.assertIn("xlsx", err)
        self.assertEqual(self.fake.commands, [])

    def test_coarse_category_lists_candidates(self):
        _, _, out = self.ingest(category="外套")
        self.assertTrue(out["category"]["needs_vision"])
        self.assertGreater(len(out["category"]["candidates"]), 1)
        cat = self.field("类目")
        self.assertIsNone(cat["值"])
        self.assertEqual(cat["状态"], ["待确认"])


class LaunchYearSourceTest(Base):
    def test_erp_launch_time_is_not_ingested(self):
        import cli.ingest_erp as ie
        self.assertNotIn("上市时间", ie.ERP_FIELD_KEYS)


class OcrTest(Base):
    def product(self):
        from cli._common import make_store
        store = make_store(TOKEN, self.fake)
        batch = store.ensure_batch("b1", "店A", "ou_1")
        return store.upsert_product(batch, "wt9", "名", "半身裙")

    def apply(self, rid, reply):
        return cli("apply_ocr", ["--base-token", TOKEN, "--product", rid,
                                 "--washlabel", write_json(self.tmp, "w.json", reply)], self.fake)

    def test_material_99_5_blocks_writes(self):
        rid = self.product()
        code, out, _ = self.apply(rid, ocr([("棉", "44.5%"), ("涤纶", "55%")]))
        self.assertEqual(code, 0)
        self.assertTrue(out["material_errors"])
        self.assertEqual(out["written"], [])
        self.assertEqual(self.rows(), [])

    def test_malformed_reply_writes_nothing(self):
        rid = self.product()
        for reply in ("识别结果如下：棉 100%", {"sections": ["SHELL"]}, {"sections": "x"}):
            code, out, _ = self.apply(rid, reply)
            self.assertEqual(code, 0)
            self.assertTrue(out["ocr_error"], reply)
        self.assertEqual(self.rows(), [])

    def test_ocr_matches_erp_and_keeps_erp(self):
        _, rid, _ = self.ingest()
        code, out, _ = cli("apply_ocr", ["--base-token", TOKEN, "--product", rid,
                                         "--washlabel", str(WASHLABEL)], self.fake)
        self.assertEqual(code, 0)
        self.assertEqual(out["ocr_erp_mismatch"], [])
        self.assertEqual(out["written"], [])
        self.assertEqual(self.field("面料材质")["来源"], ["ERP"])

    def test_ocr_mismatch_marks_erp_pending(self):
        _, rid, _ = self.ingest(fabric="面料:100%棉")
        code, out, _ = self.apply(rid, ocr([("棉", "44.6%"), ("低弹丝", "55.4%")]))
        self.assertEqual(code, 0)
        self.assertEqual([m["part"] for m in out["ocr_erp_mismatch"]], ["主面料"])
        self.assertEqual(out["pending"], ["面料材质"])
        self.assertEqual(self.field("面料材质")["值"], "100%棉")  # ERP 优先，不被 OCR 覆盖
        self.assertEqual(self.field("面料材质")["状态"], ["待确认"])
        self.assertIn("44.6%棉 55.4%低弹丝", self.field("面料材质")["证据"])
        # 再跑一次 ingest 不得把待确认状态或值改回
        folder = os.path.join(self.tmp, "wt1")
        cli("ingest_erp", ["--base-token", TOKEN, "--folder", folder, "--shop", "店A", "--operator", "ou_1"],
            self.fake)
        self.assertEqual(self.field("面料材质")["值"], "100%棉")


class VisionTest(Base):
    def vision(self, rid, items=None, category=None):
        args = ["--base-token", TOKEN, "--product", rid]
        if items is not None:
            args += ["--vision", write_json(self.tmp, "v.json", {"items": items} if isinstance(items, list) else items)]
        if category is not None:
            args += ["--category-vision", write_json(self.tmp, "c.json", category)]
        return cli("apply_vision", args, self.fake)

    def test_low_confidence_valid_candidates_become_pending_not_missing(self):
        _, rid, _ = self.ingest()
        items = [{"key": "裙型", "value": "A字裙", "confidence": 0.3, "evidence": "e"},
                 {"key": "腰型", "value": "高腰", "confidence": 0.5, "evidence": "e"}]
        code, out, _ = self.vision(rid, items)
        self.assertEqual(code, 0)
        self.assertEqual((out["written"], out["pending"]), ([], ["裙型", "腰型"]))
        for k, cand in (("裙型", "A字裙"), ("腰型", "高腰")):
            row = self.field(k)
            self.assertEqual((row["值"], row["状态"]), (None, ["待确认"]))
            self.assertIn(cand, row["证据"])  # 候选值与置信度写进证据，运营在待确认视图可见
        st = cli("batch_status", ["--base-token", TOKEN, "--batch-no", "wt1"], self.fake)[1]
        self.assertEqual(st["next_step"], "mark_collected")  # 看图已完成，待确认不挡流程

    def test_illegal_or_empty_candidate_not_pending(self):
        _, rid, _ = self.ingest()
        code, out, _ = self.vision(rid, [{"key": "裙型", "value": "不存在的裙型", "confidence": 0.9},
                                         {"key": "腰型", "value": None, "confidence": 0.2}])
        self.assertEqual((out["written"], out["pending"]), ([], []))
        self.assertIsNone(self.field("裙型"))
        self.assertIsNone(self.field("腰型"))

    def test_required_klass3_low_confidence_is_pending_gap(self):
        from unittest import mock
        import cli.apply_vision as av
        _, rid, _ = self.ingest()
        _, rules = av.rules_for(av.make_store(TOKEN, self.fake), rid)
        for f in rules["fields"]:
            if f["key"] == "裙型":
                f["required"] = True
        with mock.patch.object(av, "rules_for", return_value=("半身裙", rules)):
            code, out, _ = self.vision(rid, [{"key": "裙型", "value": "A字裙", "confidence": 0.3},
                                             {"key": "腰型", "value": "高腰", "confidence": 0.3}])
        self.assertEqual((out["written"], out["pending"]), ([], ["裙型", "腰型"]))
        row = self.field("裙型")
        self.assertEqual((row["值"], row["状态"]), (None, ["待确认"]))

    def test_pending_candidate_blocks_default_overwrite(self):
        from unittest import mock
        import cli.apply_defaults as ad
        _, rid, _ = self.ingest()
        self.vision(rid, [{"key": "裙型", "value": "包臀裙", "confidence": 0.6, "evidence": "材质图可见"}])
        intents = {"服装 > 女装 > 半身裙": {"裙型": {"intent": "A字裙", "candidates": ["A字裙"]}}}
        with mock.patch.object(ad, "load_intents", return_value=intents):
            _, d, _ = cli("apply_defaults", ["--base-token", TOKEN, "--product", rid], self.fake)
        self.assertIn("裙型", d["skipped"])
        row = self.field("裙型")
        self.assertEqual((row["值"], row["状态"]), (None, ["待确认"]))
        self.assertIn("包臀裙", row["证据"])

    def test_high_confidence_thickness_is_written(self):
        _, rid, _ = self.ingest(category="外套")
        self.vision(rid, category={"cid": 1000003351, "confidence": 0.9, "evidence": "帽衫"})
        code, out, err = self.vision(rid, [{"key": "厚度", "value": "加绒加厚款", "confidence": 0.99,
                                            "evidence": "摇粒绒里"}])
        self.assertEqual((code, out["written"], out["pending"]), (0, ["厚度"], []), err)
        row = self.field("厚度")
        self.assertEqual((row["值"], row["状态"]), ("加绒加厚款", ["已填"]))
        cli("apply_defaults", ["--base-token", TOKEN, "--product", rid], self.fake)
        self.assertEqual(self.field("厚度")["值"], "加绒加厚款")

    def test_thickness_defaults_to_regular_without_pending(self):
        _, rid, _ = self.ingest(category="外套")
        self.vision(rid, category={"cid": 1000003351, "confidence": 0.9, "evidence": "帽衫"})
        _, out, _ = cli("apply_defaults", ["--base-token", TOKEN, "--product", rid], self.fake)
        self.assertNotIn("厚度", out["pending"])
        row = self.field("厚度")
        self.assertEqual((row["值"], row["状态"]), ("常规款", ["已填"]))
        self.assertEqual(self.field("风格")["值"], "休闲风")  # 其他默认值照常直接填

    def test_operator_confirmed_thickness_survives_reruns(self):
        from cli._common import SOURCES, make_store
        _, rid, _ = self.ingest(category="外套")
        self.vision(rid, category={"cid": 1000003351, "confidence": 0.9, "evidence": "帽衫"})
        make_store(TOKEN, self.fake).write_field_rows(rid, [{
            "字段键": "厚度", "字段名": "厚度", "值": "厚款", "来源": "人工", "置信度": None,
            "必填": False, "状态": "已填", "证据": ""}], SOURCES)
        self.vision(rid, [{"key": "厚度", "value": "加绒加厚款", "confidence": 0.99, "evidence": "e"}])
        cli("apply_defaults", ["--base-token", TOKEN, "--product", rid], self.fake)
        row = self.field("厚度")
        self.assertEqual((row["值"], row["来源"], row["状态"]), ("厚款", ["人工"], ["已填"]))

    def test_accessory_material_is_ignored_and_left_blank(self):
        _, rid, _ = self.ingest()
        code, out, err = self.vision(rid, [{"key": "辅料材质", "value": None, "unmatched": ["金属拉链"],
                                            "confidence": 0.9, "evidence": "细节图门襟"}])
        self.assertEqual(code, 0, err)
        self.assertEqual((out["written"], out["pending"]), ([], []))
        self.assertIsNone(self.field("辅料材质"))  # 不看图、默认留空

    def test_defaults_fill_launch_year_and_skip_plus_size(self):
        from unittest import mock
        import cli.apply_defaults as ad
        _, rid, _ = self.ingest(category="外套")
        self.vision(rid, category={"cid": 1000003351, "confidence": 0.9, "evidence": "帽衫"})
        with mock.patch.object(ad, "current_year", return_value=2031):
            code, out, err = cli("apply_defaults", ["--base-token", TOKEN, "--product", rid], self.fake)
        self.assertEqual(code, 0, err)
        row = self.field("上市时间")
        self.assertEqual((row["值"], row["来源"], row["状态"]), ("2031", ["默认值"], ["已填"]))
        self.assertIsNone(self.field("是否加大码"))  # 会议：加大码不填
        self.assertIsNone(self.field("弹力"))  # 弹力不是默认值

    def test_stretch_from_erp_main_fabric_keeps_material_source(self):
        _, rid, _ = self.ingest(category="外套")
        self.vision(rid, category={"cid": 1000003351, "confidence": 0.9, "evidence": "帽衫"})
        code, out, err = cli("derive_stretch", ["--base-token", TOKEN, "--product", rid], self.fake)
        self.assertEqual((code, out["written"]), (0, ["弹力"]), err)
        row = self.field("弹力")
        self.assertEqual((row["值"], row["来源"], row["状态"]), ("微弹力", ["ERP"], ["已填"]))
        self.assertIn("低弹丝", row["证据"])
        self.assertEqual(cli("derive_stretch", ["--base-token", TOKEN, "--product", rid], self.fake)[1]["skipped"], ["弹力"])

    def test_stretch_without_rib_spandex_leak_and_unknown_level_stays_pending(self):
        _, rid, _ = self.ingest(category="外套", fabric="面料:90%棉 10%氨纶")
        self.vision(rid, category={"cid": 1000003351, "confidence": 0.9, "evidence": "帽衫"})
        _, out, _ = cli("derive_stretch", ["--base-token", TOKEN, "--product", rid], self.fake)
        self.assertEqual(out["pending"], ["弹力"])
        self.assertEqual((self.field("弹力")["值"], self.field("弹力")["状态"]), (None, ["待确认"]))

    def test_stretch_manual_material_is_not_judged_for_the_operator(self):
        from cli._common import SOURCES, make_store
        _, rid, _ = self.ingest(category="外套")
        self.vision(rid, category={"cid": 1000003351, "confidence": 0.9, "evidence": "帽衫"})
        make_store(TOKEN, self.fake).write_field_rows(rid, [{
            "字段键": "面料材质", "字段名": "面料材质", "值": "100%棉", "来源": "人工", "置信度": None,
            "必填": True, "状态": "已填", "证据": ""}], SOURCES)
        _, out, _ = cli("derive_stretch", ["--base-token", TOKEN, "--product", rid], self.fake)
        self.assertEqual(out["pending"], ["弹力"])
        self.assertIn("人工", self.field("弹力")["证据"])

    def test_stretch_without_composition_is_pending_then_filled_on_rerun(self):
        _, rid, _ = self.ingest(category="外套", fabric=None)
        self.vision(rid, category={"cid": 1000003351, "confidence": 0.9, "evidence": "帽衫"})
        args = ["--base-token", TOKEN, "--product", rid]
        _, out, _ = cli("derive_stretch", args, self.fake)
        self.assertIn("弹力", out["pending"])
        self.assertEqual((self.field("弹力")["值"], self.field("弹力")["状态"]), (None, ["待确认"]))
        cli("apply_ocr", args + ["--washlabel", write_json(self.tmp, "w.json", ocr([("棉", "100%")]))], self.fake)
        cli("derive_stretch", args, self.fake)
        self.assertEqual((self.field("弹力")["值"], self.field("弹力")["状态"]), ("无弹力", ["已填"]))
        self.assertEqual(self.field("弹力")["来源"], ["水洗标OCR"])

    def test_high_confidence_written_and_klass4_ignored(self):
        _, rid, _ = self.ingest()
        items = [{"key": "裙型", "value": "A字裙", "confidence": 0.95, "evidence": "e"},
                 {"key": "品牌", "value": "无品牌", "confidence": 0.99, "evidence": "e"}]
        code, out, _ = self.vision(rid, items)
        self.assertEqual(out["written"], ["裙型"])
        self.assertEqual(self.field("裙型")["来源"], ["看图"])
        self.assertIsNone(self.field("品牌")["值"])
        code, st, _ = cli("batch_status", ["--base-token", TOKEN, "--batch-no", "wt1"], self.fake)
        self.assertEqual(st["next_step"], "mark_collected")

    def test_malformed_items_reported_not_crash(self):
        _, rid, _ = self.ingest()
        for items in (["裙型"], [{"key": "裙型", "value": "A字裙", "confidence": "high"}], ["not", "json"][0]):
            code, out, err = self.vision(rid, items)
            self.assertEqual(code, 0, err)
            self.assertTrue(out["vision_error"])
        self.assertIsNone(self.field("裙型"))
        code, st, _ = cli("batch_status", ["--base-token", TOKEN, "--batch-no", "wt1"], self.fake)
        self.assertEqual(st["next_step"], "run_vision")

    def test_category_vision_picks_leaf(self):
        _, rid, _ = self.ingest(category="外套")
        code, out, _ = self.vision(rid, category={"cid": 1000003351, "confidence": 0.9, "evidence": "帽衫"})
        self.assertEqual(code, 0)
        self.assertEqual(out["category"]["value"], "1000003351")
        self.assertTrue(Path(out["category"]["rules_file"]).is_file())
        self.assertEqual(Path(out["category"]["rules_file"]).name, "1000003351.json")
        cat = self.field("类目")
        self.assertEqual((cat["值"], cat["来源"], cat["状态"]), ("1000003351", ["看图"], ["待确认"]))

    def test_category_vision_low_confidence_stays_pending(self):
        _, rid, _ = self.ingest(category="外套")
        code, out, _ = self.vision(rid, category={"cid": 1000003351, "confidence": 0.2})
        self.assertIsNone(out["category"]["value"])
        self.assertIsNone(self.field("类目")["值"])

    def test_vision_without_category_is_error_output(self):
        _, rid, _ = self.ingest(category="外套")
        code, out, _ = self.vision(rid, [{"key": "领型", "value": "圆领", "confidence": 0.9}])
        self.assertEqual(code, 0)
        self.assertIn("类目", out["vision_error"])


class SkuFromErpTest(Base):
    """SKU 尺码/商家编码以 ERP 为准：重跑 ingest 要把 Base 里错误或缺失的尺码改回 ERP 值。"""

    def test_reingest_corrects_sku_size_from_erp(self):
        folder, rid, _ = self.ingest()
        before = [r for r in self.fake.rows("SKU图片明细")]
        self.assertTrue(before)
        for r in self.fake.tables["SKU图片明细"]["rows"]:
            r["cells"]["尺码"] = "L"  # 模拟 Base 里被改错的尺码
        code, _, err = cli("ingest_erp", ["--base-token", TOKEN, "--folder", folder,
                                          "--shop", "店A", "--operator", "ou_1"], self.fake)
        self.assertEqual(code, 0, err)
        self.assertEqual(sorted(r["尺码"] for r in self.fake.rows("SKU图片明细")), sorted(r["尺码"] for r in before))
        self.assertTrue(all(r["尺码"] != "L" or r["商品编码"] for r in self.fake.rows("SKU图片明细")))


class PackageShippingFieldTest(Base):
    """包邮是全类目必填的人工字段：类目定后补 缺失 行，运营在飞书确认。"""

    def test_baofei_row_backfilled_as_required_manual(self):
        from cli._common import backfill_required, make_store
        _, rid, _ = self.ingest(category="卫衣")
        make_store(TOKEN, self.fake).write_field_rows(rid, [{
            "字段键": "类目", "字段名": "类目", "值": "1000003351", "来源": "人工", "置信度": None,
            "必填": True, "状态": "已填", "证据": ""}], ["人工", "ERP", "水洗标OCR", "看图", "默认值"])
        backfill_required(make_store(TOKEN, self.fake), rid)
        row = self.field("包邮")
        self.assertEqual((row["状态"], row["必填"], row["值"]), (["缺失"], True, None))

    def test_baoyou_defaults_to_baoyou(self):
        """包邮有默认值「包邮」，apply_defaults 直接写已填，运营可在确认视图改。"""
        _, rid, _ = self.ingest()
        code, out, err = cli("apply_defaults", ["--base-token", TOKEN, "--product", rid], self.fake)
        self.assertEqual(code, 0, err)
        row = self.field("包邮")
        self.assertEqual(row["值"], "包邮")
        self.assertNotIn("包邮", out["pending"])


class CategoryIdempotentTest(Base):
    CAT = {"cid": 1000003351, "confidence": 0.9, "evidence": "帽衫"}

    def cat_vision(self, rid, reply):
        return cli("apply_vision", ["--base-token", TOKEN, "--product", rid, "--category-vision",
                                    write_json(self.tmp, "c.json", reply)], self.fake)

    def test_rerun_after_operator_confirm_changes_nothing(self):
        _, rid, _ = self.ingest(category="外套")
        self.cat_vision(rid, self.CAT)
        for r in self.fake.tables[FIELDS]["rows"]:
            if r["cells"]["字段键"] == "类目":
                r["cells"]["状态"] = ["已填"]  # 运营确认
        before = (json.dumps(self.rows(), default=str), self.fake.rows("商品资料")[0]["类目"])
        code, out, _ = self.cat_vision(rid, {"cid": 1000008501, "confidence": 0.99})
        self.assertEqual(code, 0)
        self.assertIn("skipped", out["category"])
        self.assertEqual((json.dumps(self.rows(), default=str), self.fake.rows("商品资料")[0]["类目"]), before)
        self.assertEqual(self.field("类目")["来源"], ["看图"])

    def test_manual_category_kept_in_row_and_cell(self):
        from cli._common import SOURCES, make_store
        _, rid, _ = self.ingest(category="外套")
        make_store(TOKEN, self.fake).write_field_rows(rid, [{
            "字段键": "类目", "字段名": "类目", "值": "1000003331", "来源": "人工", "置信度": None,
            "必填": True, "状态": "已填", "证据": ""}], ["人工", "ERP", "水洗标OCR", "看图", "默认值"])
        cell = self.fake.rows("商品资料")[0]["类目"]
        self.cat_vision(rid, self.CAT)
        self.assertEqual((self.field("类目")["值"], self.field("类目")["来源"]), ("1000003331", ["人工"]))
        self.assertEqual(self.fake.rows("商品资料")[0]["类目"], cell)
        folder = os.path.join(self.tmp, "wt1")
        cli("ingest_erp", ["--base-token", TOKEN, "--folder", folder, "--shop", "店A", "--operator", "ou_1"],
            self.fake)  # ingest 重跑同样不撤销
        self.assertEqual((self.field("类目")["值"], self.field("类目")["状态"]), ("1000003331", ["已填"]))

    def test_candidates_come_from_erp_fact_on_rerun(self):
        _, rid, _ = self.ingest(category="外套")
        self.cat_vision(rid, self.CAT)  # 商品表类目格此时已是叶子路径
        code, out, _ = self.cat_vision(rid, {"cid": 1000008501, "confidence": 0.99})
        self.assertGreater(len(out["category"]["candidates"]), 1)  # 仍按 ERP 分类=外套 取多候选

    def test_rules_file_printed_by_ingest_and_vision(self):
        _, rid, out = self.ingest()  # 半身裙，唯一候选
        self.assertTrue(Path(out["category"]["rules_file"]).is_file())
        self.assertEqual(Path(out["category"]["rules_file"]).name, "1000003347.json")
        _, rid2, out2 = self.ingest(style="wt2", category="外套")
        self.assertIsNone(out2["category"]["rules_file"])
        code, o, _ = self.cat_vision(rid2, self.CAT)
        self.assertTrue(Path(o["category"]["rules_file"]).is_file())
        self.assertEqual(Path(o["category"]["rules_file"]).name, "1000003351.json")

    def test_category_without_rules_file_has_none(self):
        _, rid, out = self.ingest(style="wt3", category="外套")
        # 模拟平台没有规则时的兜底
        with mock.patch.object(self.live, "rules_file", return_value=None):
            code, o, _ = self.cat_vision(rid, {"cid": 1000008501, "confidence": 0.95})
        self.assertEqual(o["category"]["value"], "1000008501")
        self.assertIsNone(o["category"]["rules_file"])


class StallTest(Base):
    def status(self, mark=True):
        args = ["--base-token", TOKEN, "--batch-no", "wt1"] + (["--mark-collected"] if mark else [])
        return cli("batch_status", args, self.fake)[1]

    def test_pending_category_mark_collected_proceeds(self):
        self.ingest(category="外套")
        self.assertEqual(self.status(mark=False)["next_step"], "mark_collected")
        st = self.status()
        self.assertEqual(st["next_step"], "wait_confirm")
        self.assertIs(self.fake.rows("商品资料")[0]["收集完成"], True)
        self.assertIn("类目", {g["key"] for g in st["gaps"]})

    def test_category_without_rules_file_mark_collected_proceeds(self):
        _, rid, _ = self.ingest(category="外套")
        # 模拟平台没有规则：选定类目后仍能标记收集完成，不阻塞
        with mock.patch.object(self.live, "rules_file", return_value=None):
            cli("apply_vision", ["--base-token", TOKEN, "--product", rid, "--category-vision",
                                 write_json(self.tmp, "c.json", {"cid": 1000008501, "confidence": 0.95})], self.fake)
            st = self.status()
        self.assertEqual(st["next_step"], "wait_confirm")
        self.assertIn("类目", {g["key"] for g in st["gaps"]})

    def test_category_decided_after_collection_backfills_required(self):
        from cli._common import SOURCES, backfill_required, make_store
        _, rid, _ = self.ingest(category="外套")
        self.assertEqual(self.status()["next_step"], "wait_confirm")
        self.assertIsNone(self.field("品牌"))  # 类目未定，没有规则可补
        make_store(TOKEN, self.fake).write_field_rows(rid, [{
            "字段键": "类目", "字段名": "类目", "值": "1000003351", "来源": "人工", "置信度": None,
            "必填": True, "状态": "已填", "证据": ""}], SOURCES)
        st = self.status(mark=False)
        self.assertEqual(self.field("品牌")["状态"], ["缺失"])
        self.assertIn("品牌", {g["key"] for g in st["gaps"]})
        self.assertEqual(st["next_step"], "run_vision")
        cli("apply_vision", ["--base-token", TOKEN, "--product", rid, "--vision",
                             write_json(self.tmp, "v.json", {"items": []})], self.fake)
        st = self.status(mark=False)
        self.assertEqual(st["next_step"], "wait_confirm")
        self.assertIn("品牌", {g["key"] for g in st["gaps"]})
        # 第二次补行不新建
        self.assertEqual(backfill_required(make_store(TOKEN, self.fake), rid), 0)

    def test_products_category_follows_confirmed_category_row(self):
        from cli._common import SOURCES, category_path, make_store
        _, rid, _ = self.ingest(category="外套")
        self.status(mark=False)
        self.assertNotEqual(self.fake.rows("商品资料")[0]["类目"], category_path("1000003351"))  # 类目行未定
        make_store(TOKEN, self.fake).write_field_rows(rid, [{
            "字段键": "类目", "字段名": "类目", "值": "1000003351", "来源": "人工", "置信度": None,
            "必填": True, "状态": "已填", "证据": ""}], SOURCES)
        self.status(mark=False)
        self.assertEqual(self.fake.rows("商品资料")[0]["类目"], category_path("1000003351"))
        n = len(self.fake.calls("+record-batch-update"))
        self.status(mark=False)
        self.assertEqual(len(self.fake.calls("+record-batch-update")), n)  # 幂等

    def test_backfill_never_touches_existing_rows(self):
        from cli._common import backfill_required, make_store
        _, rid, _ = self.ingest()
        store = make_store(TOKEN, self.fake)
        self.assertEqual(backfill_required(store, rid), 2)  # 品牌、包邮（面料材质已有 ERP 行）
        n = len(self.fake.calls("+record-batch-create")) + len(self.fake.calls("+record-batch-update"))
        self.assertEqual(backfill_required(store, rid), 0)
        self.assertEqual(len(self.fake.calls("+record-batch-create")) + len(self.fake.calls("+record-batch-update")), n)
        self.assertEqual(self.field("面料材质")["来源"], ["ERP"])

    def test_decided_category_with_rules_still_needs_vision(self):
        self.ingest()
        st = self.status()
        self.assertEqual(st["next_step"], "run_vision")
        self.assertIsNot(self.fake.rows("商品资料")[0].get("收集完成"), True)


class DefaultsTitleMediaTest(Base):
    def test_empty_source_value_row_treated_as_manual(self):
        _, rid, _ = self.ingest()
        from cli._common import MATERIAL_SOURCES, make_store
        store = make_store(TOKEN, self.fake)
        store.write_field_rows(rid, [{"字段键": "风格", "字段名": "风格", "值": "通勤风", "来源": None,
                                      "置信度": None, "必填": False, "状态": "已填", "证据": ""}], MATERIAL_SOURCES)
        cli("apply_defaults", ["--base-token", TOKEN, "--product", rid], self.fake)
        self.assertEqual(self.field("风格")["值"], "通勤风")

    def test_defaults_never_overwrite_manual(self):
        _, rid, _ = self.ingest()
        from cli._common import SOURCES, make_store
        make_store(TOKEN, self.fake).write_field_rows(rid, [{
            "字段键": "风格", "字段名": "风格", "值": "通勤风", "来源": "人工", "置信度": None,
            "必填": False, "状态": "已填", "证据": ""}], SOURCES)
        code, out, _ = cli("apply_defaults", ["--base-token", TOKEN, "--product", rid], self.fake)
        self.assertEqual(code, 0)
        self.assertEqual(self.field("风格")["值"], "通勤风")
        self.assertEqual(self.field("风格")["来源"], ["人工"])
        brand = self.field("品牌")
        self.assertEqual(brand["值"], "ANGE QUYANG")  # 不在当前选项也直接填，抖店填写时手动输入/新建
        self.assertEqual(brand["状态"], ["已填"])
        self.assertIn("ANGE QUYANG", brand["证据"])
        self.assertEqual(self.field("草稿价")["值"], "99999")
        self.assertIn("风格", out["skipped"])
        before = self.creates()
        cli("apply_defaults", ["--base-token", TOKEN, "--product", rid], self.fake)
        self.assertEqual(self.creates(), before)
        for r in self.fake.bodies:
            if r[1] == FIELDS:
                recs = r[2].get("create_records") or list(r[2].get("update_records", {}).values())
                for cells in recs:
                    if cells.get("来源") == ["默认值"]:
                        self.assertNotIn(cells.get("值"), (None, ""))

    def test_generate_title_uses_material_and_name(self):
        _, rid, _ = self.ingest()
        code, out, _ = cli("generate_title", ["--base-token", TOKEN, "--product", rid], self.fake)
        self.assertEqual(code, 0)
        self.assertEqual(out["missing"], [])
        self.assertEqual(out["title"], "曲阳 ANGE SUNNY 【低弹丝火柴人 刺绣卫衣】")
        self.assertEqual(self.fake.rows("商品资料")[0]["标题"], out["title"])

    def test_plan_media_atomic_failure_keeps_existing_plan(self):
        folder, rid, _ = self.ingest()
        out_path = Path(folder) / "02_图片处理" / "01_识别" / "media-plan.json"
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text("old-plan", encoding="utf-8")
        with mock.patch("cli._common.os.replace", side_effect=OSError("disk full")):
            code, out, err = cli("plan_media", ["--base-token", TOKEN, "--product", rid,
                                                "--folder", folder], self.fake)
        self.assertEqual(code, 1)
        self.assertIsNone(out)
        self.assertIn("disk full", err)
        self.assertEqual(out_path.read_text(encoding="utf-8"), "old-plan")
        self.assertEqual([p.name for p in out_path.parent.iterdir()], ["media-plan.json"])

    def test_plan_media_writes_local_file(self):
        folder, rid, _ = self.ingest()
        code, out, _ = cli("plan_media", ["--base-token", TOKEN, "--product", rid, "--folder", folder], self.fake)
        self.assertEqual(code, 0)
        saved = json.loads((Path(folder) / "02_图片处理" / "01_识别" / "media-plan.json").read_text(encoding="utf-8"))
        self.assertEqual(saved, out["plan"])
        self.assertEqual(out["plan"]["main"][0]["path"], "主图/1.jpg")
        self.assertIn("模特尺码图", out["plan"]["skipped"])
        self.assertNotIn("售后保障", out["plan"]["skipped"])
        self.assertIn("模特尺码图", self.fake.rows("商品资料")[0]["图片待补说明"])

    def _write_shared_fixture(self, root):
        for rel, data in (("提示图/提示图 每款.jpg", b"tip"),
                          ("详情图/售前须知.jpg", b"pre"),
                          ("详情图/洗护方式.jpg", b"wash")):
            p = root / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(data)

    def test_plan_media_care_prefers_common_then_shared(self):
        import cli.plan_media as pm
        folder, rid, _ = self.ingest(fabric="面料:100%羊毛")
        shared_root = Path(self.tmp) / "shared"
        self._write_shared_fixture(shared_root)
        care_shared = shared_root / "养护图"
        care_shared.mkdir(parents=True)
        (care_shared / "羊毛养护图.jpg").write_bytes(b"shared-wool")
        common_care = Path(folder).resolve().parent / "_通用图" / "养护图"
        common_care.mkdir(parents=True)
        (common_care / "1 养护图 首页.jpg").write_bytes(b"common-cover")
        (common_care / "羊毛养护图.jpg").write_bytes(b"common-wool")
        with mock.patch.object(pm, "SHARED", shared_root):
            code, out, err = cli("plan_media", ["--base-token", TOKEN, "--product", rid,
                                                "--folder", folder], self.fake)
        self.assertEqual(code, 0, err)
        self.assertEqual(out["plan"]["care"], [
            {"src": "shared", "path": str(common_care / "1 养护图 首页.jpg")},
            {"src": "shared", "path": str(common_care / "羊毛养护图.jpg")},
        ])
        self.assertFalse(any(s.startswith("养护图") for s in out["plan"]["skipped"]))

    def test_plan_media_care_falls_back_to_shared_and_reports_missing_item(self):
        import cli.plan_media as pm
        folder, rid, _ = self.ingest(fabric="面料:100%羊毛")
        shared_root = Path(self.tmp) / "shared"
        self._write_shared_fixture(shared_root)
        care_shared = shared_root / "养护图"
        care_shared.mkdir(parents=True)
        (care_shared / "羊毛养护图.jpg").write_bytes(b"shared-wool")
        common_care = Path(folder).resolve().parent / "_通用图" / "养护图"
        common_care.mkdir(parents=True)
        with mock.patch.object(pm, "SHARED", shared_root):
            code, out, err = cli("plan_media", ["--base-token", TOKEN, "--product", rid,
                                                "--folder", folder], self.fake)
        self.assertEqual(code, 0, err)
        self.assertEqual(out["plan"]["care"], [
            {"src": "shared", "path": str(care_shared / "羊毛养护图.jpg")},
        ])
        self.assertIn("养护图:1 养护图 首页.jpg", out["plan"]["skipped"])
        note = self.fake.rows("商品资料")[0]["图片待补说明"]
        self.assertIn("养护图:1 养护图 首页.jpg", note)

    def test_mark_collected_then_wait_confirm(self):
        _, rid, _ = self.ingest()
        self.assertEqual(VisionTest.vision(self, rid, [])[0], 0)
        code, st, _ = cli("batch_status", ["--base-token", TOKEN, "--batch-no", "wt1", "--mark-collected"],
                          self.fake)
        self.assertEqual(st["next_step"], "wait_confirm")
        self.assertIs(self.fake.rows("商品资料")[0]["收集完成"], True)
        keys = {g["key"] for g in st["gaps"]}
        self.assertIn("类目", keys)  # 类目一律待确认
        self.assertIn("品牌", keys)  # 必填未填 -> 缺失

    def test_wait_confirm_auto_confirms_after_timeout(self):
        _, rid, _ = self.ingest()
        self.assertEqual(VisionTest.vision(self, rid, [])[0], 0)
        cli("batch_status", ["--base-token", TOKEN, "--batch-no", "wt1", "--mark-collected"], self.fake)
        self.assertIsNot(self.fake.rows("商品资料")[0].get("已确认"), True)
        code, out, _ = cli("wait_confirm", ["--base-token", TOKEN, "--batch-no", "wt1",
                                            "--auto-confirm-after", "0", "--interval", "1"], self.fake)
        self.assertEqual(code, 0)
        self.assertTrue(out["auto_confirmed"])
        self.assertEqual(out["next_step"], "done")
        self.assertIs(self.fake.rows("商品资料")[0]["已确认"], True)


class RegisterAssetsTest(Base):
    def test_register_assets_issues_no_upload(self):
        folder, rid, _ = self.ingest()
        n = len(self.fake.commands)
        code, out, _ = cli("register_assets", ["--base-token", TOKEN, "--product", rid, "--folder", folder],
                           self.fake)
        self.assertEqual(code, 0)
        self.assertEqual(out["registered"], 3)
        for c in self.fake.commands[n:]:
            self.assertIn(c[2], ("+record-list", "+record-batch-create"), c)
            self.assertFalse(any("upload" in a for a in c))
        assets = self.fake.rows("素材原件")
        self.assertEqual(sorted(a["来源证据"] for a in assets), ["主图/1.jpg", "水洗标/w.jpg", "细节图/2.jpg"])
        self.assertTrue(all(len(a["内容SHA256"]) == 64 and "原件" not in a for a in assets))
        cli("register_assets", ["--base-token", TOKEN, "--product", rid, "--folder", folder], self.fake)
        self.assertEqual(len(self.fake.rows("素材原件")), 3)


class BindingTest(unittest.TestCase):
    """不传 --base-token / --operator：Base 记在本机绑定文件，执行运营取当前登录用户。"""

    def setUp(self):
        from unittest import mock
        self.tmp = tempfile.mkdtemp()
        self.binding = os.path.join(self.tmp, "binding.json")
        patcher = mock.patch.dict(os.environ, {"ANGE_BINDING_FILE": self.binding})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.addCleanup(shutil.rmtree, self.tmp, True)
        live = live_catalog.LiveCatalog(cli=FakeDoudian(), cache_dir=Path(self.tmp) / "cache")
        live_patcher = mock.patch.object(live_catalog, "get_catalog", return_value=live)
        live_patcher.start()
        self.addCleanup(live_patcher.stop)

    def bound(self):
        return json.loads(Path(self.binding).read_text(encoding="utf-8"))

    def test_bootstrap_remembers_the_base(self):
        fake = CliFake()
        code, out, err = cli("bootstrap", [], fake)
        self.assertEqual(code, 0, err)
        self.assertEqual(self.bound()["base_token"], "bas_new")

    def test_read_binding_missing_returns_empty(self):
        from cli._common import read_binding
        self.assertFalse(os.path.exists(self.binding))
        self.assertEqual(read_binding(), {})

    def test_read_binding_invalid_json_raises_cli_error(self):
        from cli._common import CliError, read_binding
        Path(self.binding).write_text("{bad", encoding="utf-8")
        with self.assertRaises(CliError) as ctx:
            read_binding()
        msg = str(ctx.exception)
        self.assertIn(self.binding, msg)
        self.assertIn("JSON", msg)
        self.assertIn("备份", msg)

    def test_read_binding_non_dict_raises_cli_error(self):
        from cli._common import CliError, read_binding
        Path(self.binding).write_text("[]", encoding="utf-8")
        with self.assertRaises(CliError) as ctx:
            read_binding()
        msg = str(ctx.exception)
        self.assertIn(self.binding, msg)
        self.assertIn("对象", msg)
        self.assertIn("备份", msg)

    def test_write_binding_uses_unique_same_dir_temp_file(self):
        from cli._common import write_binding
        dirname = os.path.dirname(self.binding)
        seen = []
        real_replace = os.replace

        def replace(src, dst):
            seen.append((Path(src).name, Path(dst).name, os.path.dirname(src), Path(src).is_file()))
            return real_replace(src, dst)

        with mock.patch("cli._common.os.replace", side_effect=replace):
            write_binding(base_token="bas_1")
            write_binding(base_token="bas_2")
        self.assertEqual(len(seen), 2)
        for src_name, dst_name, src_dir, exists in seen:
            self.assertEqual((dst_name, src_dir, exists), ("binding.json", dirname, True))
            self.assertNotEqual(src_name, "binding.json.tmp")
        self.assertNotEqual(seen[0][0], seen[1][0])

    def test_write_binding_replace_failure_keeps_old_file_and_cleans_temp(self):
        from cli._common import write_binding
        Path(self.binding).write_text(json.dumps({"base_token": "bas_old"}), encoding="utf-8")
        with mock.patch("cli._common.os.replace", side_effect=OSError("disk full")):
            with self.assertRaises(OSError):
                write_binding(base_token="bas_new")
        self.assertEqual(self.bound()["base_token"], "bas_old")
        self.assertEqual(os.listdir(self.tmp), ["binding.json"])

    def test_corrupt_binding_scripts_fail_cleanly_without_swallowing(self):
        Path(self.binding).write_text("{bad", encoding="utf-8")
        folder = make_folder(self.tmp)
        fake = CliFake()
        cases = [("bootstrap", []),
                 ("rerun", ["--folder", folder, "--mode", "check"]),
                 ("scan_next", ["--root", self.tmp]),
                 ("ingest_erp", ["--folder", folder, "--shop", "店A"])]
        for name, args in cases:
            with self.subTest(script=name):
                code, out, err = cli(name, args, fake)
                self.assertEqual(code, 1)
                self.assertIsNone(out)
                self.assertNotIn("Traceback", err)
                self.assertIn("CliError", err)
                self.assertIn(self.binding, err)

    def test_scripts_use_the_binding_without_a_token(self):
        fake = CliFake()
        cli("bootstrap", [], fake)
        code, out, err = cli("batch_status", ["--batch-no", "wt1"], fake)
        self.assertEqual((code, out["next_step"]), (0, "validate_folder"), err)
        self.assertTrue(all("bas_new" in c for c in fake.commands[-3:] if "--base-token" in c))

    def test_no_binding_no_token_points_to_bootstrap(self):
        code, out, err = cli("batch_status", ["--batch-no", "wt1"], CliFake())
        self.assertEqual(code, 1)
        self.assertIn("bootstrap", err)

    def test_explicit_token_wins_over_binding(self):
        Path(self.binding).write_text(json.dumps({"base_token": "bas_old"}), encoding="utf-8")
        fake = CliFake()
        cli("batch_status", ["--base-token", "bas_given", "--batch-no", "wt1"], fake)
        tokens = {c[c.index("--base-token") + 1] for c in fake.commands if "--base-token" in c}
        self.assertEqual(tokens, {"bas_given"})

    def test_second_bootstrap_reuses_binding_without_searching(self):
        fake = CliFake()
        cli("bootstrap", [], fake)
        n = len(fake.commands)
        code, out, err = cli("bootstrap", [], fake)
        self.assertEqual((code, out["base_token"]), (0, "bas_new"), err)
        self.assertEqual([c for c in fake.commands[n:] if c[2] == "+title-resolve"], [])

    def test_stale_binding_is_replaced(self):
        Path(self.binding).write_text(json.dumps({"base_token": "bas_dead"}), encoding="utf-8")
        fake = CliFake()

        def exec_(argv):
            if argv[2] == "+base-get" and "bas_dead" in argv:
                return 1, json.dumps({"ok": False, "error": "not found"}), ""
            return fake(argv)

        code, out, err = cli("bootstrap", [], exec_)
        self.assertEqual((code, out["base_token"]), (0, "bas_new"), err)
        self.assertEqual(self.bound()["base_token"], "bas_new")

    def test_title_search_without_scope_creates_with_warning(self):
        fake = CliFake()

        def exec_(argv):
            if argv[2] == "+title-resolve":
                return 1, json.dumps({"ok": False, "error": {"subtype": "missing_scope",
                                                              "message": "missing required scope(s): search:docs:read"}}), ""
            return fake(argv)

        code, out, err = cli("bootstrap", [], exec_)
        self.assertEqual((code, out["base_token"]), (0, "bas_new"), err)
        self.assertIn("search:docs:read", " ".join(out["warnings"]))

    def test_other_title_search_errors_still_stop(self):
        def exec_(argv):
            if argv[2] == "+title-resolve":
                return 1, json.dumps({"ok": False, "error": "network down"}), ""
            return CliFake()(argv)

        self.assertEqual(cli("bootstrap", [], exec_)[0], 1)

    def test_ingest_remembers_the_last_style_and_folder_for_the_draft_step(self):
        fake = CliFake()
        folder = make_folder(self.tmp)
        cli("ingest_erp", ["--base-token", TOKEN, "--folder", folder, "--shop", "店A"], fake)
        self.assertEqual(self.bound()["last_batch"],
                         {"style_code": "wt1", "folder": os.path.abspath(folder), "shop": "店A",
                          "base_token": TOKEN})
        second = make_folder(self.tmp, style="wt2")
        cli("ingest_erp", ["--base-token", TOKEN, "--folder", second, "--shop", "店A"], fake)
        self.assertEqual(self.bound()["last_batch"]["style_code"], "wt2")

    def test_ingest_keeps_the_bound_base(self):
        Path(self.binding).write_text(json.dumps({"base_token": "bas_keep"}), encoding="utf-8")
        cli("ingest_erp", ["--base-token", TOKEN, "--folder", make_folder(self.tmp), "--shop", "店A"], CliFake())
        self.assertEqual(self.bound()["base_token"], "bas_keep")

    def test_ingest_needs_no_shop(self):
        fake = CliFake()
        code, out, err = cli("ingest_erp", ["--base-token", TOKEN, "--folder", make_folder(self.tmp)], fake)
        self.assertEqual(code, 0, err)
        batch = fake.rows("批次表")[0]
        self.assertEqual(batch["批次号"], "wt1")
        self.assertFalse(batch.get("目标店铺"))
        self.assertNotIn("shop", self.bound()["last_batch"])

    def test_operator_defaults_to_the_logged_in_user(self):
        fake = CliFake()
        folder = make_folder(self.tmp)
        code, out, err = cli("ingest_erp", ["--base-token", TOKEN, "--folder", folder, "--shop", "店A"], fake)
        self.assertEqual(code, 0, err)
        self.assertEqual(fake.rows("批次表")[0]["执行运营"], [{"id": "ou_me"}])
        self.assertEqual(fake.rows("商品资料")[0]["执行运营"], [{"id": "ou_me"}])

    def test_explicit_operator_still_wins(self):
        fake = CliFake()
        folder = make_folder(self.tmp)
        cli("ingest_erp", ["--base-token", TOKEN, "--folder", folder, "--shop", "店A", "--operator", "ou_x"], fake)
        self.assertEqual(fake.rows("批次表")[0]["执行运营"], [{"id": "ou_x"}])


class DeploymentRecordTest(unittest.TestCase):
    """首次建好 Base：把 Base ID 记进「部署信息」表，并由自动化通知操作员。"""

    def setUp(self):
        from unittest import mock
        self.tmp = tempfile.mkdtemp()
        patcher = mock.patch.dict(os.environ, {"ANGE_BINDING_FILE": os.path.join(self.tmp, "b.json")})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def test_first_run_records_base_id_for_the_logged_in_operator(self):
        fake = CliFake()
        code, out, err = cli("bootstrap", [], fake)
        self.assertEqual(code, 0, err)
        rows = fake.rows("部署信息")
        self.assertEqual(len(rows), 1)
        row = rows[0]
        self.assertEqual(row["Base ID"], "bas_new")
        self.assertIn("bas_new", row["Base链接"])
        self.assertEqual(row["操作员"], [{"id": "ou_me"}])
        self.assertEqual(row["提示词写法"], "Base ID：bas_new")
        self.assertTrue(row["记录时间"])
        self.assertEqual(out["deployment"], {"recorded": True, "notified_by": "workflow", "operator": "ou_me"})

    def test_record_is_written_after_every_workflow_is_enabled(self):
        fake = CliFake()
        cli("bootstrap", [], fake)
        cmds = [c[2] for c in fake.commands]
        record_at = max(i for i, c in enumerate(fake.commands)
                        if c[2] == "+record-batch-create" and "部署信息" in c)
        self.assertGreater(record_at, max(i for i, c in enumerate(cmds) if c == "+workflow-enable"))

    def test_second_run_neither_rewrites_nor_notifies_again(self):
        fake = CliFake()
        cli("bootstrap", [], fake)
        n = len(fake.commands)
        _, out, _ = cli("bootstrap", [], fake)
        self.assertEqual(len(fake.rows("部署信息")), 1)
        self.assertEqual(out["deployment"]["recorded"], False)
        self.assertEqual([c for c in fake.commands[n:] if c[2] == "+record-batch-create"], [])

    def test_adopting_a_base_without_the_row_records_it_too(self):
        fake = CliFake()
        _, out, _ = cli("bootstrap", ["--base-token", "bas_given"], fake)
        self.assertEqual(fake.rows("部署信息")[0]["Base ID"], "bas_given")

    def test_explicit_operator_is_notified_instead(self):
        fake = CliFake()
        cli("bootstrap", ["--operator", "ou_boss"], fake)
        self.assertEqual(fake.rows("部署信息")[0]["操作员"], [{"id": "ou_boss"}])

    def test_unknown_operator_still_records_base_id_with_warning(self):
        fake = CliFake()

        def exec_(argv):
            if argv[1] == "api" and argv[3] == "authen/v1/user_info":
                return 1, "", "boom"
            return fake(argv)

        code, out, err = cli("bootstrap", [], exec_)
        self.assertEqual(code, 0, err)
        row = fake.rows("部署信息")[0]
        self.assertEqual(row["Base ID"], "bas_new")
        self.assertFalse(row.get("操作员"))
        self.assertIn("操作员", " ".join(out["warnings"]))

    def test_ops_script_mode_records_but_reports_no_notification(self):
        fake = CliFake()
        deploy = dict(json.loads((ROOT / "resources/config/deploy.json").read_text(encoding="utf-8")),
                      workflow_mode="ops-script")
        _, out, _ = cli("bootstrap", [], fake, deploy=deploy)
        self.assertEqual(len(fake.rows("部署信息")), 1)
        self.assertEqual(out["deployment"]["notified_by"], None)

    def test_missing_search_scope_warning_points_to_the_deployment_table(self):
        fake = CliFake()

        def exec_(argv):
            if argv[2] == "+title-resolve":
                return 1, json.dumps({"ok": False, "error": {"subtype": "missing_scope",
                                                              "message": "missing required scope(s): search:docs:read"}}), ""
            return fake(argv)

        _, out, _ = cli("bootstrap", [], exec_)
        text = " ".join(out["warnings"])
        self.assertIn("部署信息", text)
        self.assertIn("Base ID", text)


class BootstrapTest(unittest.TestCase):
    def test_no_base_matched_creates_instead_of_exiting(self):
        class NoMatchFake(CliFake):
            def __call__(self, argv):
                if len(argv) > 2 and argv[2] == "+title-resolve":
                    self.commands.append(list(argv))
                    return 0, json.dumps({"ok": False, "error": {
                        "type": "validation", "message": "No Base matched"}}), ""
                return super().__call__(argv)

        fake = NoMatchFake()
        code, out, err = cli("bootstrap", [], fake)
        self.assertEqual(code, 0, err)
        self.assertEqual(out["base_token"], "bas_new")

    def test_creates_schema_then_second_run_no_changes(self):
        fake = CliFake()
        code, out, err = cli("bootstrap", [], fake)
        self.assertEqual(code, 0, err)
        self.assertEqual(out["base_token"], "bas_new")
        self.assertGreater(out["schema_changes"], 0)
        self.assertEqual({a["op"] for a in out["workflow_actions"]}, {"create"})
        self.assertEqual(len(fake.calls("+workflow-create")), 4)
        self.assertTrue(all(w["status"] == "enabled" for w in fake.workflows.values()))
        self.assertIn("auth", fake.commands[0])

        n = len(fake.commands)
        code, out2, err = cli("bootstrap", [], fake)
        self.assertEqual(code, 0, err)
        self.assertEqual(out2["base_token"], "bas_new")  # 按固定标题找到已有 Base，不重建
        self.assertEqual(out2["schema_changes"], 0)
        self.assertEqual({a["op"] for a in out2["workflow_actions"]}, {"noop"})
        writes = [c for c in fake.commands[n:] if c[1] == "base" and
                  any(w in c[2] for w in ("create", "update", "enable"))]
        self.assertEqual(writes, [])

    def test_notification_links_open_the_confirm_view(self):
        fake = CliFake()
        code, out, err = cli("bootstrap", [], fake)
        self.assertEqual(code, 0, err)
        base = "https://fake.feishu.cn/base/bas_new"
        self.assertEqual(out["view_links"], {
            "fields.商品确认视图": f"{base}?table=款字段表&view=vew_商品确认视图"})
        wf = next(w for w in fake.workflows.values() if w["title"] == "[AG-托管] 商品确认通知")
        self.assertEqual(wf["steps"][1]["data"]["btn_list"][0]["link"][0]["value"],
                         out["view_links"]["fields.商品确认视图"])

    def test_existing_view_columns_are_calibrated_once(self):
        fake = CliFake()
        cli("bootstrap", [], fake)
        view = fake.tables["款字段表"]["views"]["商品确认视图"]
        view["visible_fields"] = list(fake.tables["款字段表"]["schema"])  # 早期建的视图：全部列可见
        _, out, _ = cli("bootstrap", [], fake)
        self.assertEqual(sorted(view["visible_fields"]),
                         sorted(["款", "字段名", "值", "来源", "置信度", "状态", "证据"]))
        self.assertEqual(out["view_columns_updated"], ["fields.商品确认视图"])
        n = len(fake.commands)
        _, out2, _ = cli("bootstrap", [], fake)
        self.assertEqual(out2["view_columns_updated"], [])
        self.assertEqual([c for c in fake.commands[n:] if c[2] == "+view-set-visible-fields"], [])

    def test_ops_script_mode_only_lists_actions(self):
        fake = CliFake()
        deploy = dict(json.loads((ROOT / "resources/config/deploy.json").read_text(encoding="utf-8")),
                      workflow_mode="ops-script")
        code, out, err = cli("bootstrap", ["--base-token", "bas_x"], fake, deploy=deploy)
        self.assertEqual(code, 0, err)
        self.assertEqual(out["base_token"], "bas_x")
        self.assertEqual({a["op"] for a in out["workflow_actions"]}, {"create"})
        self.assertEqual(fake.calls("+workflow-create"), [])
        self.assertEqual(fake.calls("+base-create"), [])

    def test_auth_failure_is_clean_error(self):
        fake = CliFake()

        def no_auth(argv):
            if argv[1] in ("auth", "api"):
                return 1, "", "not logged in"
            return fake(argv)

        code, out, err = cli("bootstrap", [], no_auth)
        self.assertEqual(code, 1)
        self.assertIn("授权", err)
        self.assertEqual(fake.commands, [])


    def test_auth_status_removed_falls_back_to_user_info(self):
        fake = CliFake()

        def new_cli(argv):
            if argv[1] == "auth":
                return 1, "", "unknown command status"
            if argv[1] == "api":
                return 0, json.dumps({"ok": True, "identity": "user", "data": {}}), ""
            return fake(argv)

        code, out, err = cli("bootstrap", [], new_cli)
        self.assertEqual(code, 0, err)

    def test_auth_fallback_bot_identity_rejected(self):
        fake = CliFake()

        def bot(argv):
            if argv[1] == "auth":
                return 1, "", "unknown command status"
            if argv[1] == "api":
                return 0, json.dumps({"ok": True, "identity": "bot"}), ""
            return fake(argv)

        code, _, err = cli("bootstrap", [], bot)
        self.assertEqual(code, 1)
        self.assertIn("授权", err)


class PerProductBaseTest(unittest.TestCase):
    """每款独立 Base：模板复制、标题接管、binding 写入与复用。"""

    def setUp(self):
        from unittest import mock
        self.tmp = tempfile.mkdtemp()
        self.binding = os.path.join(self.tmp, "binding.json")
        patcher = mock.patch.dict(os.environ, {"ANGE_BINDING_FILE": self.binding})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def bound(self):
        return json.loads(Path(self.binding).read_text(encoding="utf-8"))

    def test_bootstrap_creates_product_base_from_template(self):
        fake = CliFake()
        folder = make_folder(self.tmp)
        code, out, err = cli("bootstrap", ["--style-code", "wt1", "--folder", folder], fake)
        self.assertEqual(code, 0, err)
        bound = self.bound()
        self.assertTrue(bound["template_base"]["base_token"])
        self.assertEqual(bound["bases"]["wt1"]["base_token"], "bas_wt1")
        self.assertEqual(bound["bases"]["wt1"]["style_code"], "wt1")
        self.assertEqual(bound["active"], {"folder": "wt1", "style_code": "wt1"})
        copies = fake.calls("+base-copy")
        self.assertEqual(len(copies), 1)
        self.assertIn("--without-content", copies[0])
        self.assertEqual(copies[0][copies[0].index("--name") + 1], "wt1")
        self.assertEqual(out["source"], "template-copy")
        self.assertEqual(out["base_token"], "bas_wt1")

    def test_second_run_reuses_product_base(self):
        fake = CliFake()
        folder = make_folder(self.tmp)
        cli("bootstrap", ["--style-code", "wt1", "--folder", folder], fake)
        code, out, err = cli("bootstrap", ["--style-code", "wt1", "--folder", folder], fake)
        self.assertEqual(code, 0, err)
        self.assertEqual(out["source"], "existing")
        self.assertEqual(len(fake.calls("+base-copy")), 1)

    def test_adopts_same_title_base_with_core_tables(self):
        fake = CliFake()
        folder = make_folder(self.tmp)
        fake.bases["wt1"] = "bas_old"
        for name in ("部署信息", "商品资料", "款字段表"):
            fake.tables[name] = {"rows": [], "fields": [], "schema": {}, "specs": {}, "views": {}}
        code, out, err = cli("bootstrap", ["--style-code", "wt1", "--folder", folder], fake)
        self.assertEqual(code, 0, err)
        self.assertEqual(out["source"], "adopted")
        self.assertEqual(self.bound()["bases"]["wt1"]["base_token"], "bas_old")
        self.assertEqual(fake.calls("+base-copy"), [])

    def test_same_title_without_core_tables_is_not_overwritten(self):
        fake = CliFake()
        folder = make_folder(self.tmp)
        fake.bases["wt1"] = "bas_user"
        code, out, err = cli("bootstrap", ["--style-code", "wt1", "--folder", folder], fake)
        self.assertEqual(code, 1)
        self.assertIn("不是本技能的结构", err)
        self.assertFalse(Path(self.binding).exists())
        self.assertEqual(fake.calls("+base-copy"), [])


    def test_warns_when_legacy_base_may_hold_the_same_product(self):
        Path(self.binding).write_text(json.dumps({"base_token": "bas_legacy"}), encoding="utf-8")
        fake = CliFake()
        folder = make_folder(self.tmp)
        code, out, err = cli("bootstrap", ["--style-code", "wt1", "--folder", folder], fake)
        self.assertEqual(code, 0, err)
        text = " ".join(out["warnings"])
        self.assertIn("两套数据并存", text)
        self.assertIn("wt1", text)

    def test_missing_search_scope_warns_about_duplicate(self):
        fake = CliFake()

        def exec_(argv):
            if argv[2] == "+title-resolve":
                return 1, json.dumps({"ok": False, "error": {
                    "subtype": "missing_scope", "message": "missing required scope(s): search:docs:read"}}), ""
            return fake(argv)

        folder = make_folder(self.tmp)
        code, out, err = cli("bootstrap", ["--style-code", "wt1", "--folder", folder], exec_)
        self.assertEqual(code, 0, err)
        self.assertIn("两套数据并存", " ".join(out["warnings"]))

    def test_clean_install_has_no_duplicate_warning(self):
        fake = CliFake()
        folder = make_folder(self.tmp)
        code, out, err = cli("bootstrap", ["--style-code", "wt1", "--folder", folder], fake)
        self.assertEqual(code, 0, err)
        self.assertNotIn("两套数据并存", " ".join(out["warnings"]))


class RerunTest(unittest.TestCase):
    """rerun.py：只读检查、全量复位、只重跑 B。"""

    def setUp(self):
        from unittest import mock
        self.tmp = tempfile.mkdtemp()
        patcher = mock.patch.dict(os.environ, {"ANGE_BINDING_FILE": os.path.join(self.tmp, "binding.json")})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.addCleanup(shutil.rmtree, self.tmp, True)
        live = live_catalog.LiveCatalog(cli=FakeDoudian(), cache_dir=Path(self.tmp) / "cache")
        live_patcher = mock.patch.object(live_catalog, "get_catalog", return_value=live)
        live_patcher.start()
        self.addCleanup(live_patcher.stop)
        self.fake = CliFake()
        self.folder = make_folder(self.tmp)
        code, out, err = cli("ingest_erp", ["--base-token", TOKEN, "--folder", self.folder,
                                            "--shop", "店A", "--operator", "ou_1"], self.fake)
        self.assertEqual(code, 0, err)
        self.rid = out["products"][0]["record_id"]

    def product(self):
        return self.fake.rows("商品资料")[0]

    def set_state(self, **flags):
        from cli._common import make_store
        store = make_store(TOKEN, self.fake)
        for name, value in flags.items():
            store.set_product_flag(self.rid, name, value)

    def rerun(self, mode):
        return cli("rerun", ["--base-token", TOKEN, "--folder", self.folder,
                             "--style-code", "wt1", "--mode", mode], self.fake)

    def test_check_reports_uploaded_product(self):
        self.set_state(资料状态="已确认", 草稿状态="草稿已保存", 草稿ID="d1")
        code, out, err = self.rerun("check")
        self.assertEqual(code, 0, err)
        self.assertTrue(out["uploaded"])
        self.assertEqual((out["草稿ID"], out["source"]), ("d1", "product"))

    def test_full_resets_collection_and_keeps_draft_id(self):
        self.set_state(资料状态="已确认", 草稿状态="草稿已保存", 草稿ID="d1",
                       收集完成=True, 已确认=True)
        code, out, err = self.rerun("full")
        self.assertEqual(code, 0, err)
        row = self.product()
        self.assertEqual((out["next_step"], out["had_draft"]), ("run_vision", True))
        self.assertEqual((row.get("草稿状态"), row.get("草稿ID")), ("未开始", "d1"))
        self.assertIsNot(row.get("收集完成"), True)
        self.assertIsNot(row.get("已确认"), True)

    def test_b_keeps_collection_and_clears_draft_state(self):
        self.set_state(资料状态="已确认", 草稿状态="草稿已保存", 草稿ID="d1",
                       收集完成=True, 已确认=True)
        code, out, err = self.rerun("b")
        self.assertEqual(code, 0, err)
        row = self.product()
        self.assertEqual(out["next_step"], "b_draft")
        self.assertEqual((row.get("草稿状态"), row.get("草稿ID")), ("未开始", "d1"))
        self.assertIs(row.get("收集完成"), True)
        self.assertIs(row.get("已确认"), True)

    def test_missing_product_reports_not_found(self):
        self.fake.tables["商品资料"]["rows"].clear()
        code, out, err = self.rerun("check")
        self.assertEqual(code, 0, err)
        self.assertFalse(out["found"])
        self.assertFalse(out["uploaded"])

    def test_check_without_any_base_reports_not_found(self):
        code, out, err = cli("rerun", ["--folder", self.folder, "--style-code", "wt1", "--mode", "check"],
                             FakeLark())
        self.assertEqual(code, 0, err)
        self.assertFalse(out["found"])

    def _bind_previous_style(self):
        from unittest import mock
        Path(os.environ["ANGE_BINDING_FILE"]).write_text(json.dumps({
            "bases": {"wt1": {"style_code": "wt1", "base_token": TOKEN}},
            "active": {"folder": "wt1", "style_code": "wt1"}}, ensure_ascii=False), encoding="utf-8")

    def test_check_new_unbound_style_reports_not_found(self):
        self.set_state(资料状态="已确认", 草稿状态="草稿已保存", 草稿ID="d1")
        self._bind_previous_style()
        code, out, err = cli("rerun", ["--folder", "/x/wt2", "--style-code", "wt2", "--mode", "check"],
                             self.fake)
        self.assertEqual(code, 0, err)
        self.assertFalse(out["found"])

    def test_full_new_unbound_style_does_not_touch_previous_base(self):
        self.set_state(资料状态="已确认", 草稿状态="草稿已保存", 草稿ID="d1")
        self._bind_previous_style()
        code, out, err = cli("rerun", ["--folder", "/x/wt2", "--style-code", "wt2", "--mode", "full"],
                             self.fake)
        self.assertEqual(code, 1)
        self.assertIn("bootstrap", err)
        row = self.product()
        self.assertEqual((row.get("草稿状态"), row.get("草稿ID")), ("草稿已保存", "d1"))


class ResolveOrderTest(unittest.TestCase):
    """写操作的 Base 解析顺序（_common.resolve_base_token）。"""

    def setUp(self):
        from unittest import mock
        self.tmp = tempfile.mkdtemp()
        self.binding = os.path.join(self.tmp, "binding.json")
        patcher = mock.patch.dict(os.environ, {"ANGE_BINDING_FILE": self.binding})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def write(self, data):
        Path(self.binding).write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")

    def resolve(self, **kw):
        from cli._common import resolve_base_token
        return resolve_base_token(kw.get("explicit"), folder=kw.get("folder"), style_code=kw.get("style_code"))

    def test_explicit_wins(self):
        self.write({"base_token": "bas_legacy", "bases": {"wt1": {"base_token": "bas_1"}}})
        self.assertEqual(self.resolve(explicit="bas_given", folder="/x/wt1"), "bas_given")

    def test_folder_entry_wins_over_active(self):
        self.write({"bases": {"wt1": {"base_token": "bas_1"}, "wt2": {"base_token": "bas_2"}},
                    "active": {"folder": "wt2", "style_code": "wt2"}})
        self.assertEqual(self.resolve(folder="/x/wt1"), "bas_1")

    def test_style_code_entry_when_folder_unknown(self):
        self.write({"bases": {"dirA": {"style_code": "wt9", "base_token": "bas_9"}}})
        self.assertEqual(self.resolve(style_code="wt9"), "bas_9")

    def test_last_batch_token_only_when_product_bases_exist(self):
        self.write({"bases": {"dirA": {"style_code": "wtA", "base_token": "bas_a"}},
                    "last_batch": {"style_code": "wtB", "base_token": "bas_b"}, "base_token": "bas_legacy"})
        self.assertEqual(self.resolve(), "bas_b")

    def test_legacy_only_when_no_product_bases(self):
        self.write({"base_token": "bas_legacy"})
        self.assertEqual(self.resolve(), "bas_legacy")

    def test_legacy_never_used_after_split(self):
        self.write({"bases": {"dirA": {"style_code": "wtA", "base_token": "bas_a"}},
                    "base_token": "bas_legacy"})
        with self.assertRaises(Exception) as ctx:
            self.resolve(style_code="wtZ")
        self.assertIn("bootstrap", str(ctx.exception))

    def test_explicit_identity_not_bound_does_not_fall_back_to_active_or_last(self):
        self.write({"bases": {"wt1": {"style_code": "wt1", "base_token": "bas_1"}},
                    "active": {"folder": "wt1", "style_code": "wt1"},
                    "last_batch": {"style_code": "wt1", "base_token": "bas_1"}})
        for kw in ({"folder": "/x/wt2"}, {"style_code": "wt2"}, {"folder": "/x/wt2", "style_code": "wt2"}):
            with self.assertRaises(Exception) as ctx:
                self.resolve(**kw)
            self.assertIn("bootstrap", str(ctx.exception))


class ScanNextTest(unittest.TestCase):
    """scan_next：按款自己的 Base 判断已处理，未绑定的按待处理。"""

    def setUp(self):
        from unittest import mock
        self.tmp = tempfile.mkdtemp()
        self.root = Path(self.tmp) / "素材库"
        for name in ("wt1", "wt2"):
            (self.root / name / "01_原始资料").mkdir(parents=True)
        self.binding = os.path.join(self.tmp, "binding.json")
        patcher = mock.patch.dict(os.environ, {"ANGE_BINDING_FILE": self.binding,
                                               "ANGE_WORKSPACE_ROOT": str(self.root)})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.fake = CliFake()

    def bind(self, data):
        Path(self.binding).write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")

    def add_products(self, rows):
        from cli._common import make_store
        make_store(TOKEN, self.fake)._create("products", rows)

    def scan(self):
        code, out, err = cli("scan_next", [], self.fake)
        self.assertEqual(code, 0, err)
        return out

    def test_done_product_is_skipped_through_its_own_base(self):
        self.bind({"bases": {"wt1": {"style_code": "wt1", "base_token": "bas_1"}}})
        self.add_products([{"款式键": "wt1", "资料状态": "已确认", "草稿状态": "草稿已保存"}])
        out = self.scan()
        self.assertEqual((out["total"], out["done"]), (2, ["wt1"]))
        self.assertEqual([p["style_code"] for p in out["pending"]], ["wt2"])
        self.assertEqual(out["selected"]["style_code"], "wt2")

    def test_title_match_finds_the_product_base(self):
        self.bind({})
        self.fake.bases["wt1"] = "bas_1"
        self.fake.bases["wt2"] = "bas_2"
        self.add_products([{"款式键": "wt1", "资料状态": "已确认", "草稿状态": "草稿已保存"},
                           {"款式键": "wt2", "资料状态": "待确认", "草稿状态": "未开始"}])
        out = self.scan()
        self.assertEqual(out["done"], ["wt1"])
        self.assertEqual(out["selected"]["style_code"], "wt2")

    def test_folder_name_differs_from_erp_code_still_found(self):
        # 目录名是「手工夹」，ERP 里的改款编码是 wt1：仍用 wt1 去 Base 里找到已完成的记录
        from unittest import mock
        self.bind({"bases": {"手工夹": {"style_code": "wt1", "base_token": "bas_1"}}})
        self.add_products([{"款式键": "wt1", "资料状态": "已确认", "草稿状态": "草稿已保存"}])
        with mock.patch("cli.scan_next.erp_style_code", side_effect=lambda f: "wt1"):
            (self.root / "手工夹" / "01_原始资料").mkdir(parents=True)
            out = self.scan()
        self.assertEqual(out["done"], ["手工夹"])
        self.assertFalse(any(p["path"].endswith("手工夹") for p in out["pending"]))

    def test_unrelated_single_row_base_does_not_mark_folder_done(self):
        # 旧 Base 只有一行（别的款且已完成）：不能把本款误判为已完成
        self.bind({"base_token": TOKEN})
        self.add_products([{"款式键": "wt9", "资料状态": "已确认", "草稿状态": "草稿已保存"}])
        out = self.scan()
        self.assertEqual(out["done"], [])

    def test_unbound_folders_stay_pending(self):
        self.bind({})
        out = self.scan()
        self.assertEqual([p["style_code"] for p in out["pending"]], ["wt1", "wt2"])
        self.assertEqual(out["done"], [])


class SkillDocTest(unittest.TestCase):
    def test_skill_md_lists_all_cli_scripts(self):
        text = (ROOT / "SKILL.md").read_text(encoding="utf-8")
        scripts = [p.name for p in CLI_DIR.glob("*.py") if not p.name.startswith("_")]
        self.assertGreaterEqual(len(scripts), 10)
        for name in scripts:
            self.assertIn(name, text)

    def test_skill_md_privacy_and_boundary(self):
        text = (ROOT / "SKILL.md").read_text(encoding="utf-8")
        for phrase in ("name: doudian-listing-api", "图片OCR验证", "豆包", "sha256", "只建草稿", "已确认",
                       "references/prep/vision-prompt.md", "references/prep/washlabel-prompt.md",
                       "references/prep/category-vision-prompt.md", "next_step"):
            self.assertIn(phrase, text)


class RealSampleEndToEndTest(Base):
    """不依赖仓库外真实样例：用同结构的合成款目录跑完整 A 段链路。"""

    def setUp(self):
        super().setUp()
        self.fake = CliFake()  # bootstrap 需要 auth status

    def make_sample_folder(self):
        folder = Path(self.tmp) / "wt26101392"
        raw = folder / "01_原始资料"
        raw.mkdir(parents=True)
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.append(["款式编码", "商品编码", "颜色", "规格", "商品名称", "面料成分", "分类"])
        sizes = ("XS", "S", "M", "L")
        for i, size in enumerate(sizes):
            ws.append(["wt26101392" if i == 0 else None, f"0wt26101392{i}", "蓝色", size,
                       "火柴人  刺绣卫衣" if i == 0 else None,
                       SAMPLE_FABRIC if i == 0 else None, "外套" if i == 0 else None])
        wb.save(raw / "商品资料.xlsx")
        dirs = (("主图", "01_主图.jpg"), ("主图3x4", "01_主图.jpg"),
                ("模特尺码图", "尺码图.jpg"), ("规格图", "蓝色.jpg"),
                ("水洗标", "01_水洗标.jpg"))
        for d, name in dirs:
            p = folder / "03_成图" / d
            p.mkdir(parents=True)
            (p / name).write_bytes(f"{d}{name}".encode())
        details = folder / "03_成图" / "细节图"
        details.mkdir(parents=True)
        for i in range(6):
            (details / f"0{i + 1}_细节图.jpg").write_bytes(f"detail{i}".encode())
        return str(folder)

    def test_synthetic_folder_to_batch_status(self):
        folder = self.make_sample_folder()
        fake = self.fake
        self.assertEqual(cli("validate_folder", ["--folder", folder], fake)[0], 0)
        code, boot, err = cli("bootstrap", [], fake)
        self.assertEqual(code, 0, err)
        token = boot["base_token"]
        code, ing, err = cli("ingest_erp", ["--base-token", token, "--folder", folder,
                                            "--shop", "店A", "--operator", "ou_1"], fake)
        self.assertEqual(code, 0, err)
        rid = ing["products"][0]["record_id"]
        self.assertTrue(ing["category"]["needs_vision"])  # 分类=外套，多候选
        common = ["--base-token", token, "--product", rid]
        code, assets, err = cli("register_assets", common + ["--folder", folder], fake)
        self.assertEqual(code, 0, err)
        self.assertEqual(assets["registered"], 11)
        code, o, err = cli("apply_ocr", common + ["--washlabel", str(WASHLABEL)], fake)
        self.assertEqual(code, 0, err)
        self.assertEqual((o["ocr_erp_mismatch"], o["material_errors"]), ([], []))
        cat = write_json(self.tmp, "c.json", json.dumps({
            "cid": 1000003351, "confidence": 0.92, "evidence": "卫衣"}))
        code, o, err = cli("apply_vision", common + ["--category-vision", cat], fake)
        self.assertEqual(code, 0, err)
        rules_file = Path(o["category"]["rules_file"])
        self.assertTrue(rules_file.is_file())
        self.assertEqual(rules_file.name, "1000003351.json")
        vis = write_json(self.tmp, "v.json", {"items": [
            {"key": "袖长", "value": "长袖", "confidence": 0.95, "evidence": "袖口在手腕"},
            {"key": "领型", "value": "圆领", "confidence": 0.6, "evidence": "领口"}]})
        code, o, err = cli("apply_vision", common + ["--vision", vis], fake)
        self.assertEqual(code, 0, err)
        self.assertEqual((o["written"], o["pending"]), (["袖长"], ["领型"]))
        code, o, err = cli("apply_defaults", common, fake)
        self.assertEqual(code, 0, err)
        self.assertEqual(self.field("适用年龄")["值"], "18岁以上")  # 卫衣无对应项也直接填
        self.assertEqual(self.field("品牌")["值"], "ANGE QUYANG")
        code, o, err = cli("plan_media", common + ["--folder", folder], fake)
        self.assertEqual(code, 0, err)
        self.assertEqual(o["plan"]["skipped"], ["白底图"])
        self.assertTrue((Path(folder) / "02_图片处理" / "01_识别" / "media-plan.json").is_file())
        code, o, err = cli("generate_title", common, fake)
        self.assertEqual(code, 0, err)
        self.assertIn("低弹丝", o["title"])
        code, st, err = cli("batch_status", ["--base-token", token, "--batch-no", "wt26101392",
                                             "--mark-collected"], fake)
        self.assertEqual(code, 0, err)
        self.assertEqual(st["next_step"], "wait_confirm")
        # 品牌/厚度/年龄/季节已直接填；版型/袖型在卫衣选项里没有，仍需平台新建
        self.assertEqual({g["key"] for g in st["gaps"]},
                         {"类目", "领型", "服装版型", "袖型"})


if __name__ == "__main__":
    unittest.main()
