import json
import os
import tempfile
import unittest
from pathlib import Path

from base.runner import PAYLOAD_DIR, BaseError, LarkRunner
from base.store import BaseStore
from tests.base.fake_lark import FakeLark

CONTRACT = json.loads(
    (Path(__file__).resolve().parents[4] / "resources/config/base-contract.json").read_text(encoding="utf-8"))
SOURCES = CONTRACT["sources"]
TABLES = {k: f"tbl_{k}" for k in CONTRACT["tables"]}


def make(page_cap=None):
    fake = FakeLark(page_cap=page_cap)
    store = BaseStore(LarkRunner(exec=fake), "bas_test", TABLES)
    return fake, store


def row(key, value, source="ERP", status="已填"):
    return {"字段键": key, "字段名": key, "值": value, "来源": source, "置信度": 1.0,
            "必填": True, "状态": status, "证据": ""}


class RunnerTest(unittest.TestCase):
    def test_runner_raises_on_not_ok(self):
        runner = LarkRunner(exec=lambda argv: (0, json.dumps({"ok": False}), ""))
        with self.assertRaises(BaseError):
            runner.run(["base", "+record-list"])

    def test_runner_raises_on_nonzero_exit(self):
        runner = LarkRunner(exec=lambda argv: (1, "", "boom"))
        with self.assertRaises(BaseError):
            runner.run(["base", "+record-list"])

    def test_runner_appends_identity_and_format(self):
        seen = []

        def fake_exec(argv):
            seen.append(argv)
            return 0, '{"ok": true, "data": {}}', ""

        LarkRunner(exec=fake_exec).run(["base", "+record-list"])
        self.assertEqual(seen[0], ["lark-cli", "base", "+record-list", "--as", "user", "--format", "json"])


class RunnerJsonFileTest(unittest.TestCase):
    def test_large_payload_passed_via_at_file_and_removed(self):
        seen = {}

        def fake_exec(argv):
            arg = argv[argv.index("--json") + 1]
            seen["arg"] = arg
            seen["exists"] = Path(arg[1:]).exists()
            seen["records"] = len(json.loads(Path(arg[1:]).read_text(encoding="utf-8"))["create_records"])
            return 0, '{"ok": true, "data": {}}', ""

        body = json.dumps({"create_records": [{"值": "中" * 20} for _ in range(200)]}, ensure_ascii=False)
        LarkRunner(exec=fake_exec).run(["base", "+record-batch-create", "--json", body])
        self.assertTrue(seen["arg"].startswith("@"))
        self.assertNotIn("\\", seen["arg"])
        self.assertFalse(os.path.isabs(seen["arg"][1:]))
        self.assertNotIn("..", seen["arg"].split("/"))
        self.assertTrue(seen["exists"])
        self.assertEqual(seen["records"], 200)
        self.assertFalse(Path(seen["arg"][1:]).exists())
        self.assertFalse(Path(PAYLOAD_DIR).exists())

    def test_json_as_last_arg_does_not_crash(self):
        runner = LarkRunner(exec=lambda argv: (0, '{"ok": true, "data": {}}', ""))
        runner.run(["base", "+record-batch-create", "--json"])

    def test_fake_rejects_absolute_and_parent_at_paths(self):
        fake = FakeLark()
        for bad in (str(Path(tempfile.gettempdir()) / "x.json"), "../x.json", "/x.json"):
            code, out, _ = fake(["lark-cli", "base", "+record-batch-create", "--table-id", "t", "--json", "@" + bad])
            self.assertFalse(json.loads(out)["ok"], bad)


class StoreTest(unittest.TestCase):
    def setUp(self):
        self.fake, self.store = make()
        self.batch = self.store.ensure_batch("B1", "店A", "ou_1")
        self.product = self.store.upsert_product(self.batch, "S001", "T恤", "女装")

    def test_ensure_batch_idempotent(self):
        again = self.store.ensure_batch("B1", "店A", "ou_1")
        self.assertEqual(again, self.batch)
        self.assertEqual(len(self.fake.rows(TABLES["batches"])), 1)

    def test_upsert_product_idempotent(self):
        again = self.store.upsert_product(self.batch, "S001", "T恤", "女装")
        self.assertEqual(again, self.product)
        self.assertEqual(len(self.fake.rows(TABLES["products"])), 1)
        self.assertEqual([p["record_id"] for p in self.store.list_products(self.batch)], [self.product])
        self.assertEqual(self.store.get_product(self.product)["商品名称"], "T恤")

    def test_set_product_flag(self):
        self.store.set_product_flag(self.product, "收集完成", True)
        self.assertIs(self.store.get_product(self.product)["收集完成"], True)

    def test_write_field_rows_skips_lower_priority(self):
        self.store.write_field_rows(self.product, [row("材质", "棉", "人工")], SOURCES)
        res = self.store.write_field_rows(self.product, [row("材质", "涤纶", "看图")], SOURCES)
        self.assertEqual(res, {"created": 0, "updated": 0, "skipped": 1})
        self.assertEqual(self.store.read_field_rows(self.product)["材质"]["值"], "棉")

    def test_hand_filled_row_without_source_not_overwritten(self):
        self.store.write_field_rows(self.product, [row("材质", "棉", None)], SOURCES)
        res = self.store.write_field_rows(self.product, [row("材质", "涤纶", "ERP")], SOURCES)
        self.assertEqual(res, {"created": 0, "updated": 0, "skipped": 1})
        self.assertEqual(self.store.read_field_rows(self.product)["材质"]["值"], "棉")

    def test_higher_priority_overwrites(self):
        self.store.write_field_rows(self.product, [row("材质", "涤纶", "看图")], SOURCES)
        res = self.store.write_field_rows(self.product, [row("材质", "棉", "人工")], SOURCES)
        self.assertEqual(res["updated"], 1)
        cur = self.store.read_field_rows(self.product)["材质"]
        self.assertEqual((cur["值"], cur["来源"]), ("棉", "人工"))

    def test_empty_incoming_never_overwrites_existing(self):
        self.store.write_field_rows(self.product, [row("材质", "涤纶", "看图")], SOURCES)
        res = self.store.write_field_rows(self.product, [row("材质", None, "人工")], SOURCES)
        self.assertEqual(res, {"created": 0, "updated": 0, "skipped": 1})
        self.assertEqual(self.store.read_field_rows(self.product)["材质"]["值"], "涤纶")

    def test_pending_only_written_when_no_value(self):
        self.store.write_field_rows(self.product, [row("材质", "棉", "人工")], SOURCES)
        res = self.store.write_field_rows(self.product, [row("材质", None, None, "待确认")], SOURCES)
        self.assertEqual(res["skipped"], 1)
        # 空值的缺失行可被标为待确认
        self.store.write_field_rows(self.product, [row("面料", None, None, "缺失")], SOURCES)
        res = self.store.write_field_rows(self.product, [row("面料", None, None, "待确认")], SOURCES)
        self.assertEqual(res["updated"], 1)
        self.assertEqual(self.store.read_field_rows(self.product)["面料"]["状态"], "待确认")

    def test_write_field_rows_second_run_no_writes(self):
        rows = [row("材质", "棉"), row("颜色", "红"), row("面料", None, None, "缺失")]
        first = self.store.write_field_rows(self.product, rows, SOURCES)
        self.assertEqual(first["created"], 3)
        second = self.store.write_field_rows(self.product, rows, SOURCES)
        self.assertEqual(second, {"created": 0, "updated": 0, "skipped": 3})

    def test_batches_split_at_200(self):
        rows = [row(f"k{i}", f"v{i}") for i in range(450)]
        res = self.store.write_field_rows(self.product, rows, SOURCES)
        self.assertEqual(res["created"], 450)
        sizes = [len(b["create_records"]) for cmd, tbl, b in self.fake.bodies
                 if cmd == "+record-batch-create" and tbl == TABLES["fields"]]
        self.assertEqual(sizes, [200, 200, 50])

    def test_updates_split_at_200(self):
        self.store.write_field_rows(self.product, [row(f"k{i}", "x", "看图") for i in range(450)], SOURCES)
        before = len(self.fake.calls("+record-batch-update"))
        res = self.store.write_field_rows(self.product, [row(f"k{i}", "y", "人工") for i in range(450)], SOURCES)
        self.assertEqual(res["updated"], 450)
        self.assertEqual(len(self.fake.calls("+record-batch-update")) - before, 3)

    def test_read_paginates(self):
        fake, store = make(page_cap=7)
        b = store.ensure_batch("B1", "店A", "ou_1")
        p = store.upsert_product(b, "S001", "T恤", "女装")
        store.write_field_rows(p, [row(f"k{i}", "v") for i in range(30)], SOURCES)
        self.assertEqual(len(store.read_field_rows(p)), 30)

    def test_write_skus_partial_failure_recovers_without_duplicates(self):
        # 超过 200 行分两块写：第二块失败后，重跑只补缺的行，不重复、不丢行
        skus = [{"merchant_code": f"wt{i:04d}", "color": "蓝色", "size": "S"} for i in range(250)]
        calls = {"n": 0}

        def flaky(argv):
            if "+record-batch-create" in argv:
                calls["n"] += 1
                if calls["n"] == 2:
                    return 1, "", "network down"
            return self.fake(argv)

        flaky_store = BaseStore(LarkRunner(exec=flaky), "bas_test", TABLES)
        with self.assertRaises(BaseError):
            flaky_store.write_skus(self.product, skus)
        self.assertEqual(len(self.fake.rows(TABLES["sku_images"])), 200)

        self.assertEqual(self.store.write_skus(self.product, skus), 50)
        codes = [r["商品编码"] for r in self.fake.rows(TABLES["sku_images"])]
        self.assertEqual(len(codes), 250)
        self.assertEqual(len(set(codes)), 250)

    def test_write_skus_idempotent_keeps_leading_zero(self):
        skus = [{"merchant_code": "00123", "color": "红", "size": "M"}]
        self.assertEqual(self.store.write_skus(self.product, skus), 1)
        self.assertEqual(self.store.write_skus(self.product, skus), 0)
        rows = self.fake.rows(TABLES["sku_images"])
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["商品编码"], "00123")

    def test_add_asset_idempotent_by_hash_and_never_uploads(self):
        with tempfile.TemporaryDirectory() as tmp:
            f = Path(tmp) / "main.jpg"
            f.write_bytes(b"not-an-image")
            rid1 = self.store.add_asset(self.product, "主图", str(f))
            rid2 = self.store.add_asset(self.product, "主图", str(f))
        self.assertEqual(rid1, rid2)
        rows = self.fake.rows(TABLES["assets"])
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["图片用途"], "主图")
        self.assertEqual(rows[0]["素材键"], "main.jpg")
        self.assertEqual(len(rows[0]["内容SHA256"]), 64)
        self.assertNotIn("原件", rows[0])
        self.assertEqual(len(self.store.list_assets(self.product)), 1)
        self.assertFalse([c for c in self.fake.commands if "upload" in " ".join(c)])

    def test_add_asset_stores_relative_path(self):
        with tempfile.TemporaryDirectory() as tmp:
            f = Path(tmp) / "sub" / "a.jpg"
            f.parent.mkdir()
            f.write_bytes(b"x")
            self.store.add_asset(self.product, "主图", str(f), base_dir=tmp)
        self.assertEqual(self.fake.rows(TABLES["assets"])[0]["来源证据"], "sub/a.jpg")

    def test_duplicate_field_key_raises(self):
        with self.assertRaisesRegex(ValueError, "材质"):
            self.store.write_field_rows(self.product, [row("材质", "a"), row("材质", "b")], SOURCES)

    def test_add_log(self):
        self.store.add_log({"type": "ingest", "title": "导入完成"})
        rows = self.fake.rows(TABLES["runs"])
        self.assertEqual(rows[0]["流水键"], "导入完成")


if __name__ == "__main__":
    unittest.main()
