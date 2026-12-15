import unittest

from core.materials import validate_parts


def _part(index, *comps):
    return {"index": index, "components": [{"name": n, "percent": p} for n, p in comps]}


class ValidatePartsTest(unittest.TestCase):
    def test_main_and_lining_roles(self):
        r = validate_parts({"parts": [_part(1, ("羊毛", 70), ("锦纶", 30)), _part(2, ("涤纶", 100))]})
        self.assertTrue(r["ok"])
        self.assertEqual([p["role"] for p in r["parts"]], ["主面料", "里料"])
        self.assertEqual(r["errors"], [])

    def test_other_part_role(self):
        r = validate_parts({"parts": [_part(3, ("棉", 100))]})
        self.assertTrue(r["ok"])
        self.assertEqual(r["parts"][0]["role"], "其他部件")

    def test_up_not_rewritten(self):
        r = validate_parts({"parts": [_part(1, ("羊毛", 70), ("UP", 30))]})
        self.assertTrue(r["ok"])
        self.assertEqual(r["parts"][0]["components"][1]["name"], "UP")

    def test_sum_99_5_blocks(self):
        r = validate_parts({"parts": [_part(1, ("羊毛", 70), ("锦纶", 29.5))]})
        self.assertFalse(r["ok"])
        self.assertIn("主面料", r["errors"][0])
        self.assertIn("99.5", r["errors"][0])
        self.assertEqual(len(r["parts"]), 1)

    def test_rest_keyword_blocks(self):
        r = validate_parts({"parts": [_part(1, ("羊毛", 70), ("其余", None))]})
        self.assertFalse(r["ok"])
        self.assertIn("主面料", r["errors"][0])
        self.assertIn("其余", r["errors"][0])

    def test_empty_parts_blocks(self):
        r = validate_parts({"parts": []})
        self.assertFalse(r["ok"])
        self.assertTrue(r["errors"])

    def test_each_part_checked_separately(self):
        r = validate_parts({"parts": [_part(1, ("羊毛", 100)), _part(2, ("涤纶", 90))]})
        self.assertFalse(r["ok"])
        self.assertEqual(len(r["errors"]), 1)
        self.assertIn("里料", r["errors"][0])


if __name__ == "__main__":
    unittest.main()
