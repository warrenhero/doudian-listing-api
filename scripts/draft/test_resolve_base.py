import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).with_name("resolve_base.py")


def run(binding_file, *args):
    env = dict(os.environ, ANGE_BINDING_FILE=binding_file)
    return subprocess.run([sys.executable, "-I", str(SCRIPT), *args], capture_output=True, text=True,
                          encoding="utf-8", env=env)


class ResolveBaseTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.file = os.path.join(self.dir, "binding.json")

    def test_reads_the_token_written_by_the_prep_skill(self):
        Path(self.file).write_text(json.dumps({"base_token": "bas_x", "base_url": "https://h/base/bas_x"}), encoding="utf-8")
        p = run(self.file)
        self.assertEqual(p.returncode, 0, p.stderr)
        out = json.loads(p.stdout)
        self.assertEqual((out["base_token"], out["source"]), ("bas_x", "legacy"))

    def per_product(self):
        Path(self.file).write_text(json.dumps({
            "base_token": "bas_legacy",
            "bases": {"wt1": {"style_code": "wt1", "base_token": "bas_1", "base_url": "https://h/base/bas_1"},
                      "wt2": {"style_code": "wt2", "base_token": "bas_2", "base_url": "https://h/base/bas_2"}},
            "active": {"folder": "wt2", "style_code": "wt2"}}, ensure_ascii=False), encoding="utf-8")

    def test_style_code_picks_its_own_base(self):
        self.per_product()
        out = json.loads(run(self.file, "--style-code", "wt1").stdout)
        self.assertEqual((out["base_token"], out["source"]), ("bas_1", "product"))

    def test_folder_picks_base_by_folder_name(self):
        self.per_product()
        out = json.loads(run(self.file, "--folder", "/x/wt1").stdout)
        self.assertEqual(out["base_token"], "bas_1")

    def test_active_used_without_arguments(self):
        self.per_product()
        out = json.loads(run(self.file).stdout)
        self.assertEqual(out["base_token"], "bas_2")

    def test_returns_the_last_style_and_folder_from_the_prep_step(self):
        Path(self.file).write_text(json.dumps({
            "base_token": "bas_x", "last_batch": {"style_code": "wt1", "folder": "/p/wt1", "shop": "店A"}}),
            encoding="utf-8")
        out = json.loads(run(self.file).stdout)
        self.assertEqual(out["last_batch"], {"style_code": "wt1", "folder": "/p/wt1", "shop": "店A"})

    def test_no_last_batch_is_null_not_an_error(self):
        Path(self.file).write_text(json.dumps({"base_token": "bas_x"}), encoding="utf-8")
        p = run(self.file)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIsNone(json.loads(p.stdout)["last_batch"])

    def test_missing_binding_tells_to_run_bootstrap(self):
        p = run(self.file)
        self.assertEqual(p.returncode, 1)
        self.assertIn("bootstrap", p.stderr)

    def test_binding_without_token_is_an_error(self):
        Path(self.file).write_text("{}", encoding="utf-8")
        self.assertEqual(run(self.file).returncode, 1)

    def test_legacy_token_not_used_when_per_product_bases_exist(self):
        Path(self.file).write_text(json.dumps({
            "base_token": "bas_legacy",
            "bases": {"wt1": {"style_code": "wt1", "base_token": "bas_1"}}}), encoding="utf-8")
        self.assertEqual(run(self.file).returncode, 1)

    def test_unbound_explicit_style_does_not_fall_back_to_last_batch_or_legacy(self):
        Path(self.file).write_text(json.dumps({
            "bases": {"wt1": {"style_code": "wt1", "base_token": "bas_1"}},
            "base_token": "bas_legacy",
            "last_batch": {"style_code": "wt1", "base_token": "bas_1"}}), encoding="utf-8")
        p = run(self.file, "--style-code", "wt2", "--folder", "/x/wt2")
        self.assertEqual(p.returncode, 1, p.stdout)


if __name__ == "__main__":
    unittest.main()
