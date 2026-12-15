import unittest

from core.stretch import stretch_from_fabric


def level(text):
    return stretch_from_fabric(text)[0]


class StretchTest(unittest.TestCase):
    def test_low_elastic_yarn_is_slight_stretch(self):
        self.assertEqual("微弹力", level("44.6%棉 55.4%低弹丝"))

    def test_no_elastic_fiber(self):
        self.assertEqual("无弹力", level("60%棉 40%聚酯纤维"))

    def test_small_spandex_share_is_slight_stretch(self):
        self.assertEqual("微弹力", level("95.1%棉 4.9%氨纶"))
        self.assertEqual("微弹力", level("97%棉 3%聚氨酯弹性纤维（氨纶）"))

    def test_only_none_or_slight_is_ever_decided(self):
        for text in ("95%棉 5%氨纶", "90%棉 10%氨纶", "40%棉 54%低弹丝 6%氨纶"):
            value, reason = stretch_from_fabric(text)
            self.assertIsNone(value, text)
            self.assertIn("无弹力/微弹力", reason)

    def test_elastic_fiber_without_a_rule_is_undecided(self):
        value, reason = stretch_from_fabric("50%棉 50%高弹丝")
        self.assertIsNone(value)
        self.assertIn("高弹丝", reason)

    def test_missing_or_incomplete_composition_is_undecided(self):
        for text in (None, "", "棉", "44.6%棉"):
            self.assertIsNone(level(text), text)


if __name__ == "__main__":
    unittest.main()
