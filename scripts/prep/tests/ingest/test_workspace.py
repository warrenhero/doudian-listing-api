import tempfile
import unittest
from pathlib import Path

from ingest.workspace import is_style_dir, list_dirs, product_states, scan


def style(root, name, marker="01_原始资料"):
    (root / name / marker).mkdir(parents=True)
    return root / name


class ScanTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def test_dirs_sorted_and_underscore_skipped(self):
        style(self.root, "wt2")
        style(self.root, "wt1")
        (self.root / "_通用图").mkdir()
        self.assertEqual([d.name for d in list_dirs(self.root)], ["wt1", "wt2"])

    def test_final_dir_alone_counts_as_style(self):
        # 生图 skill 跑完后原始资料可能为空
        (self.root / "wt1" / "03_成图").mkdir(parents=True)
        self.assertTrue(is_style_dir(self.root / "wt1"))
        (self.root / "empty").mkdir()
        self.assertFalse(is_style_dir(self.root / "empty"))

    def test_first_pending_selected_in_name_order(self):
        style(self.root, "wt1")
        style(self.root, "wt2")
        style(self.root, "wt3")
        states = {"wt1": {"资料状态": "已确认", "草稿状态": "草稿已保存"},
                  "wt3": {"资料状态": "待确认", "草稿状态": "未开始"}}
        result = scan(self.root, states)
        self.assertEqual(result["done"], ["wt1"])
        self.assertEqual([p["style_code"] for p in result["pending"]], ["wt2", "wt3"])
        self.assertEqual(result["selected"]["style_code"], "wt2")

    def test_confirmed_without_draft_is_still_pending(self):
        style(self.root, "wt1")
        states = {"wt1": {"资料状态": "已确认", "草稿状态": "未开始"}}
        self.assertEqual(scan(self.root, states)["selected"]["style_code"], "wt1")

    def test_all_done_selects_nothing(self):
        style(self.root, "wt1")
        states = {"wt1": {"资料状态": "已确认", "草稿状态": "草稿已保存"}}
        self.assertIsNone(scan(self.root, states)["selected"])

    def test_unknown_dir_is_pending(self):
        style(self.root, "wt9")
        self.assertEqual(scan(self.root, {})["selected"]["style_code"], "wt9")

    def test_missing_root_raises(self):
        with self.assertRaises(ValueError):
            list_dirs(self.root / "nope")

    def test_pending_reports_erp_code_when_folder_name_differs(self):
        # 目录名不是改款编码时，待处理项的 style_code 以 ERP 编码为准，目录仍是 path
        style(self.root, "手工夹")
        result = scan(self.root, {}, erp_codes={"手工夹": "wt7"})
        self.assertEqual(result["selected"]["style_code"], "wt7")
        self.assertEqual(result["selected"]["path"], str(self.root / "手工夹").replace("\\", "/"))

    def test_done_matched_by_folder_name_key(self):
        style(self.root, "手工夹")
        states = {"手工夹": {"资料状态": "已确认", "草稿状态": "草稿已保存"}}
        self.assertEqual(scan(self.root, states, erp_codes={"手工夹": "wt7"})["done"], ["手工夹"])

    def test_product_states_unwraps_select(self):
        class Store:
            def _rows(self, table):
                assert table == "products"
                return [{"款式键": "wt1", "资料状态": ["已确认"], "草稿状态": ["草稿已保存"]},
                        {"款式键": None, "资料状态": ["待确认"], "草稿状态": ["未开始"]}]

        self.assertEqual(product_states(Store()), {"wt1": {"资料状态": "已确认", "草稿状态": "草稿已保存"}})


if __name__ == "__main__":
    unittest.main()
