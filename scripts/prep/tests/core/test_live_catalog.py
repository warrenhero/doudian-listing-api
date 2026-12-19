#!/usr/bin/env python3
"""Live A-stage category catalog: API call minimization, persistent cache, rule adaptation."""
import copy
import json
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from core import live_catalog

CID_W = 10
CID_SKIRT = 11


class FakeApi:
    def __init__(self):
        self.calls = []
        self.fail_schema = False
        self.tree = {
            0: [{"id": 1, "name": "服装", "is_leaf": False, "enable": True}],
            1: [
                {"id": 2, "name": "女装", "is_leaf": False, "enable": True},
                {"id": 3, "name": "男装", "is_leaf": False, "enable": True},
            ],
            2: [
                {"id": CID_W, "name": "卫衣", "is_leaf": True, "enable": True},
                {"id": CID_SKIRT, "name": "半身裙", "is_leaf": True, "enable": True},
            ],
            3: [{"id": 20, "name": "卫衣", "is_leaf": True, "enable": True}],
        }
        self.schema = {
            "tpl_type": 2,
            "data": [
                {"property_id": 785, "property_name": "面料材质", "type": "multi_value_measure",
                 "required": 1, "diy_type": 1, "options": [],
                 "measure_templates": [{"template_id": 873, "value_modules": [
                     {"module_id": 1854, "input_type": "enum_diy", "values": [{"value_name": "棉"}],
                      "units": []},
                     {"module_id": 1855, "input_type": "input", "values": [],
                      "units": [{"unit_id": 15, "unit_name": "%"}]}]}]},
                {"property_id": 1687, "property_name": "品牌", "type": "select",
                 "required": 1, "diy_type": 0, "options": []},
                {"property_id": 2592, "property_name": "风格", "type": "multi_select",
                 "required": 0, "diy_type": 1,
                 "options": [{"value_id": 1, "name": "休闲风"}, {"value_id": 2, "name": "通勤风"}]},
                {"property_id": 241, "property_name": "厚度", "type": "select",
                 "required": 0, "diy_type": 1,
                 "options": [{"value_id": 10, "name": "常规款"}, {"value_id": 11, "name": "加厚款"}]},
                {"property_id": 3171, "property_name": "货号", "type": "text",
                 "required": 0, "diy_type": 0, "options": []},
            ],
        }
        self.rule = {
            "product_spec_rule": {"support_property_diy": True, "required_spec_details": [
                {"sell_property_id": 2752, "sell_property_name": "颜色分类", "support_diy": True,
                 "property_values": [
                     {"sell_property_value_id": 1, "sell_property_value_name": "黑色"},
                     {"sell_property_value_id": 2, "sell_property_value_name": "杏色"},
                 ]},
                {"sell_property_id": 4704, "sell_property_name": "尺码大小", "support_diy": False,
                 "property_values": [{"sell_property_value_id": 3, "sell_property_value_name": "S"}]},
            ]},
            "component_template_rule": {"support_template_sub_type": "clothing"},
        }

    def api(self, method, path, data=None, *, dry_run=False):
        self.calls.append((method, path, copy.deepcopy(data)))
        if path == "/shop/getShopCategory":
            return copy.deepcopy(self.tree.get(int(data["cid"]), []))
        if path == "/product/getCatePropertyV2":
            if self.fail_schema:
                raise live_catalog.LiveError("模拟读取失败")
            return copy.deepcopy(self.schema)
        if path == "/product/getProductUpdateRule":
            return copy.deepcopy(self.rule)
        raise AssertionError(f"unexpected api {path}")

    def called_paths(self):
        return [c[1] for c in self.calls]


class TreeCacheTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.cache = Path(self.tmp.name) / "cache"

    def tearDown(self):
        self.tmp.cleanup()

    def test_candidates_resolve_shared_prefix_and_reuse_disk_cache(self):
        api = FakeApi()
        hints = {"外套": ["服装 > 女装 > 卫衣", "服装 > 女装 > 半身裙"]}
        cat = live_catalog.LiveCatalog(cli=api, cache_dir=self.cache)
        got = cat.candidates_for("外套", hints)
        self.assertEqual(got, [
            {"cid": CID_W, "path": "服装 > 女装 > 卫衣"},
            {"cid": CID_SKIRT, "path": "服装 > 女装 > 半身裙"},
        ])
        self.assertEqual([c[2]["cid"] for c in api.calls], [0, 1, 2])
        self.assertEqual(cat.path_for(CID_W), "服装 > 女装 > 卫衣")
        self.assertEqual(cat.path_for(CID_SKIRT), "服装 > 女装 > 半身裙")

        api2 = FakeApi()
        cat2 = live_catalog.LiveCatalog(cli=api2, cache_dir=self.cache)
        self.assertEqual(cat2.candidates_for("外套", hints), got)
        self.assertEqual(api2.calls, [])
        self.assertEqual(cat2.path_for(CID_W), "服装 > 女装 > 卫衣")

    def test_full_path_candidate_and_unknown_path(self):
        api = FakeApi()
        cat = live_catalog.LiveCatalog(cli=api, cache_dir=self.cache)
        self.assertEqual(cat.candidates_for("服装 > 女装 > 卫衣", {}),
                         [{"cid": CID_W, "path": "服装 > 女装 > 卫衣"}])
        self.assertIsNone(cat.path_for(20))
        self.assertEqual(cat.resolve_path("服装 > 男装 > 卫衣"), 20)
        self.assertEqual(cat.path_for(20), "服装 > 男装 > 卫衣")
        self.assertEqual(cat.candidates_for("服装 > 女装 > 不存在", {}), [])

    def test_tree_cache_expiry_refetches_nodes(self):
        now = [1000.0]
        api = FakeApi()
        cat = live_catalog.LiveCatalog(cli=api, cache_dir=self.cache, tree_ttl=10, clock=lambda: now[0])
        cat.candidates_for("服装 > 女装 > 卫衣", {})
        self.assertEqual(len(api.calls), 3)
        now[0] += 20
        cat2 = live_catalog.LiveCatalog(cli=api, cache_dir=self.cache, tree_ttl=10, clock=lambda: now[0])
        cat2.candidates_for("服装 > 女装 > 卫衣", {})
        self.assertEqual(len(api.calls), 6)


class RulesCacheTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.cache = Path(self.tmp.name) / "cache"

    def tearDown(self):
        self.tmp.cleanup()

    def test_rules_from_live_schema_and_cached_file(self):
        api = FakeApi()
        cat = live_catalog.LiveCatalog(cli=api, cache_dir=self.cache)
        cat.candidates_for("服装 > 女装 > 卫衣", {})  # 正常流程先确定类目路径
        api.calls.clear()
        rules = cat.rules(CID_W)
        self.assertEqual(rules["category"], "卫衣")
        self.assertEqual(rules["rules_version"], "live-1")
        by = {f["key"]: f for f in rules["fields"]}
        self.assertEqual(by["面料材质"]["type"], "composition")
        self.assertEqual(by["面料材质"]["id"], "785")
        self.assertTrue(by["面料材质"]["required"])
        self.assertTrue(by["面料材质"]["composition"])
        self.assertEqual(by["面料材质"]["composition"][0]["modules"][0]["options"], ["棉"])
        self.assertEqual(by["品牌"]["type"], "select")
        self.assertFalse(by["品牌"]["allow_custom"])
        self.assertEqual(by["风格"]["type"], "select")
        self.assertTrue(by["风格"]["multi"])
        self.assertEqual(by["风格"]["options"], ["休闲风", "通勤风"])
        self.assertEqual(by["厚度"]["klass"], 3)
        self.assertEqual(by["货号"]["type"], "text")
        self.assertEqual(api.called_paths(), ["/product/getCatePropertyV2"])

        path = Path(cat.rules_file(CID_W))
        self.assertTrue(path.is_file())
        self.assertEqual(path.name, f"{CID_W}.json")
        self.assertEqual(json.loads(path.read_text(encoding="utf-8")), rules)
        self.assertEqual(api.called_paths().count("/product/getCatePropertyV2"), 1)

        api2 = FakeApi()
        cat2 = live_catalog.LiveCatalog(cli=api2, cache_dir=self.cache)
        self.assertEqual(cat2.rules(CID_W), rules)
        self.assertEqual(api2.calls, [])
        self.assertEqual(cat2.rules_file(CID_W), str(path.resolve()))

    def test_schema_cache_expiry_refetches(self):
        now = [1000.0]
        api = FakeApi()
        cat = live_catalog.LiveCatalog(cli=api, cache_dir=self.cache, schema_ttl=10, clock=lambda: now[0])
        cat.rules(CID_W)
        self.assertEqual(api.called_paths().count("/product/getCatePropertyV2"), 1)
        now[0] += 20
        cat2 = live_catalog.LiveCatalog(cli=api, cache_dir=self.cache, schema_ttl=10, clock=lambda: now[0])
        cat2.rules(CID_W)
        self.assertEqual(api.called_paths().count("/product/getCatePropertyV2"), 2)

    def test_corrupt_cache_is_ignored(self):
        self.cache.mkdir(parents=True)
        (self.cache / "category-schema.json").write_text("{not json", encoding="utf-8")
        (self.cache / "category-tree.json").write_text("[]", encoding="utf-8")
        api = FakeApi()
        cat = live_catalog.LiveCatalog(cli=api, cache_dir=self.cache)
        self.assertEqual(cat.rules(CID_W)["category"], str(CID_W))
        self.assertEqual(cat.candidates_for("服装 > 女装 > 卫衣", {})[0]["cid"], CID_W)


class CacheConcurrencyTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.cache = Path(self.tmp.name) / "cache"

    def tearDown(self):
        self.tmp.cleanup()

    def test_tree_saves_merge_with_disk_and_keep_both_processes_writes(self):
        api = FakeApi()
        cat1 = live_catalog.LiveCatalog(cli=api, cache_dir=self.cache, clock=lambda: 1000.0)
        cat2 = live_catalog.LiveCatalog(cli=api, cache_dir=self.cache, clock=lambda: 2000.0)
        cat2._tree_data()  # 两个实例各自持有旧的空内存树
        cat1.resolve_path("服装 > 女装 > 卫衣")
        cat2.resolve_path("服装 > 男装 > 卫衣")

        disk = json.loads((self.cache / "category-tree.json").read_text(encoding="utf-8"))
        self.assertIn("2", disk["nodes"])
        self.assertIn("3", disk["nodes"])
        self.assertIn(str(CID_W), disk["paths"])
        self.assertIn("20", disk["paths"])
        self.assertIn("2", cat2._tree_data()["nodes"])  # 保存后本实例内存也同步为合并结果
        self.assertEqual(list(self.cache.glob("*.tmp")) + list(self.cache.glob("*.lock")), [])

    def test_schema_and_rule_saves_merge_different_cids(self):
        api = FakeApi()
        cat1 = live_catalog.LiveCatalog(cli=api, cache_dir=self.cache)
        cat2 = live_catalog.LiveCatalog(cli=api, cache_dir=self.cache)
        cat2._schema_data()  # 持有旧内存
        cat2._rule_data()
        cat1.rules(CID_W)
        cat1.color_capability(CID_W)
        cat2.rules(CID_SKIRT)
        cat2.color_capability(CID_SKIRT)

        schema = json.loads((self.cache / "category-schema.json").read_text(encoding="utf-8"))
        self.assertEqual(set(schema["items"]), {str(CID_W), str(CID_SKIRT)})
        rules = json.loads((self.cache / "category-rules.json").read_text(encoding="utf-8"))
        self.assertEqual(set(rules["items"]), {str(CID_W), str(CID_SKIRT)})
        rule_path = Path(cat2.rules_file(CID_SKIRT))
        self.assertTrue(rule_path.is_file())
        self.assertEqual(list(rule_path.parent.glob("*.tmp")) + list(rule_path.parent.glob("*.lock")), [])
        self.assertEqual(list(self.cache.glob("*.tmp")) + list(self.cache.glob("*.lock")), [])

    def test_same_key_uses_current_write(self):
        now = [1000.0]
        api = FakeApi()
        cat1 = live_catalog.LiveCatalog(cli=api, cache_dir=self.cache, schema_ttl=10, clock=lambda: now[0])
        cat2 = live_catalog.LiveCatalog(cli=api, cache_dir=self.cache, schema_ttl=10, clock=lambda: now[0])
        cat2._schema_data()  # 持有旧内存，保存时同 key 应以本次写入为准
        cat1.rules(CID_W)
        now[0] += 20
        cat2.rules(CID_W)
        schema = json.loads((self.cache / "category-schema.json").read_text(encoding="utf-8"))
        self.assertEqual(schema["items"][str(CID_W)]["fetched_at"], 1020.0)

    def test_stale_lock_is_reclaimed_and_removed(self):
        self.cache.mkdir(parents=True)
        lock = self.cache / ".cache.lock"
        lock.write_text("stale", encoding="utf-8")
        old = time.time() - 60
        os.utime(lock, (old, old))
        api = FakeApi()
        cat = live_catalog.LiveCatalog(cli=api, cache_dir=self.cache, lock_stale=1.0, lock_timeout=1.0)
        cat.rules(CID_W)
        self.assertFalse(lock.exists())

    def test_lock_timeout_raises_without_waiting_long(self):
        self.cache.mkdir(parents=True)
        lock = self.cache / ".cache.lock"
        lock.write_text("busy", encoding="utf-8")
        api = FakeApi()
        cat = live_catalog.LiveCatalog(cli=api, cache_dir=self.cache, lock_timeout=0.05)
        with self.assertRaises(live_catalog.LiveError):
            cat.rules(CID_W)
        self.assertTrue(lock.exists())

    def test_write_json_cleans_temp_on_replace_failure(self):
        path = self.cache / "x.json"
        with mock.patch("core.live_catalog.os.replace", side_effect=OSError("boom")):
            with self.assertRaises(OSError):
                live_catalog._write_json(path, {"a": 1})
        self.assertEqual(list(self.cache.iterdir()), [])


class ColorCapabilityTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.cache = Path(self.tmp.name) / "cache"

    def tearDown(self):
        self.tmp.cleanup()

    def test_color_capability_uses_update_rule_and_caches(self):
        api = FakeApi()
        cat = live_catalog.LiveCatalog(cli=api, cache_dir=self.cache)
        self.assertEqual(cat.color_capability(CID_W), {
            "options": {"黑色", "杏色"}, "allow_custom": True, "disable_add": False})
        self.assertEqual(api.called_paths(), ["/product/getProductUpdateRule"])
        api2 = FakeApi()
        cat2 = live_catalog.LiveCatalog(cli=api2, cache_dir=self.cache)
        self.assertEqual(cat2.color_capability(CID_W)["options"], {"黑色", "杏色"})
        self.assertEqual(api2.calls, [])

    def test_disable_add_follows_support_property_diy_false(self):
        api = FakeApi()
        api.rule["product_spec_rule"]["support_property_diy"] = False
        cat = live_catalog.LiveCatalog(cli=api, cache_dir=self.cache)
        cap = cat.color_capability(CID_W)
        self.assertTrue(cap["allow_custom"])
        self.assertTrue(cap["disable_add"])

    def test_missing_color_dimension_raises_live_error(self):
        api = FakeApi()
        api.rule["product_spec_rule"]["required_spec_details"] = [
            {"sell_property_name": "尺码大小", "support_diy": False, "property_values": []}]
        cat = live_catalog.LiveCatalog(cli=api, cache_dir=self.cache)
        with self.assertRaises(live_catalog.LiveError):
            cat.color_capability(CID_W)


if __name__ == "__main__":
    unittest.main()
