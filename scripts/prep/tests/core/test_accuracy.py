import unittest

from core.accuracy import compare_vision


def ok(value):
    return {"value": value, "source": "看图", "confidence": 0.9, "evidence": "e"}


def pend(candidate=None):
    return {"value": None, "source": None, "confidence": 0.3, "evidence": "e",
            "pending": True, "candidate": candidate}


class AccuracyTest(unittest.TestCase):
    def test_correct_wrong_pending_counts(self):
        gated = {"领型": ok("V领"), "袖长": ok("短袖"), "裙型": pend("A字裙")}
        truth = {"领型": "V领", "袖长": "长袖", "裙型": "A字裙"}
        r = compare_vision(gated, truth)
        self.assertEqual((r["total"], r["correct"], r["wrong"], r["pending"]), (3, 1, 1, 1))
        by_key = {x["key"]: x for x in r["rows"]}
        self.assertEqual(by_key["领型"], {"key": "领型", "truth": "V领", "got": "V领", "result": "correct"})
        self.assertEqual(by_key["袖长"]["result"], "wrong")
        self.assertEqual(by_key["裙型"]["result"], "pending")
        self.assertIsNone(by_key["裙型"]["got"])

    def test_missing_key_counts_as_pending(self):
        r = compare_vision({}, {"领型": "V领"})
        self.assertEqual((r["total"], r["correct"], r["wrong"], r["pending"]), (1, 0, 0, 1))
        self.assertEqual(r["rows"][0]["result"], "pending")

    def test_total_equals_truth_size(self):
        gated = {"领型": ok("V领"), "多余": ok("x")}
        r = compare_vision(gated, {"领型": "V领", "袖长": "短袖"})
        self.assertEqual(r["total"], 2)
        self.assertEqual(len(r["rows"]), 2)
        self.assertEqual(r["correct"] + r["wrong"] + r["pending"], r["total"])


if __name__ == "__main__":
    unittest.main()
