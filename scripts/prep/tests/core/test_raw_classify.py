import unittest

from core.raw_classify import normalize_reply, parse_identify


class ParseIdentifyTest(unittest.TestCase):
    def test_purposes_format_maps_english_ids_and_unknown(self):
        data = {
            "purposes": {"a.JPG": "main", "b.jpg": "detail", "c.jpg": "wash_label",
                         "d.jpg": "model_size", "e.jpg": "spec", "f.jpg": "unknown"},
            "spec_colors": {"e.jpg": "蓝色"},
        }
        out = parse_identify(data)
        self.assertEqual(out["errors"], [])
        self.assertEqual(out["purposes"], {"a.JPG": "主图", "b.jpg": "细节图", "c.jpg": "水洗标",
                                           "d.jpg": "模特尺码图", "e.jpg": "规格图", "f.jpg": ""})
        self.assertEqual(out["spec_colors"], {"e.jpg": "蓝色"})

    def test_spec_colors_derived_from_image_skill_selection_groups(self):
        data = {
            "purposes": {"black.jpg": "spec", "white.jpg": "spec", "main.jpg": "main"},
            "selection": {"colors": [{"name": "黑色", "images": ["black.jpg", "main.jpg"]},
                                     {"name": "白色", "images": ["white.jpg"]}]},
        }
        out = parse_identify(data)
        self.assertEqual(out["spec_colors"], {"black.jpg": "黑色", "white.jpg": "白色"})

    def test_legacy_items_format_still_parsed(self):
        data = {"items": [{"file": "a.jpg", "usage": "白底图"},
                          {"file": "b.jpg", "usage": "未识别"},
                          {"file": "c.jpg", "usage": "主图3x4"}]}
        out = parse_identify(data)
        self.assertEqual(out["errors"], [])
        self.assertEqual(out["purposes"], {"a.jpg": "白底图", "b.jpg": ""})

    def test_invalid_purpose_recorded_as_error(self):
        out = parse_identify({"purposes": {"a.jpg": "banner"}})
        self.assertTrue(any("未知用途" in e for e in out["errors"]))

    def test_missing_sections_is_error(self):
        out = parse_identify({"foo": 1})
        self.assertTrue(out["errors"])


class NormalizeReplyTest(unittest.TestCase):
    def test_case_insensitive_and_stem_canonicalization(self):
        out = normalize_reply(
            {"images": [{"file": "_dsc0189.jpg", "purpose": "main"},
                        {"file": "DETAIL", "purpose": "detail"}]},
            ["_DSC0189.JPG", "detail.JPG"], ["蓝色"])
        self.assertEqual(out, {"purposes": {"_DSC0189.JPG": "main", "detail.JPG": "detail"},
                               "spec_colors": {}})

    def test_missing_extra_duplicate_unknown_purpose_and_no_main_rejected(self):
        raw = ["a.jpg", "b.jpg"]
        cases = [
            ({"images": [{"file": "a.jpg", "purpose": "main"}]}, "未分类"),
            ({"images": [{"file": "a.jpg", "purpose": "main"}, {"file": "b.jpg", "purpose": "detail"},
                         {"file": "x.jpg", "purpose": "detail"}]}, "不存在"),
            ({"images": [{"file": "a.jpg", "purpose": "main"}, {"file": "a.jpg", "purpose": "detail"}]}, "重复"),
            ({"images": [{"file": "a.jpg", "purpose": "main"}, {"file": "b.jpg", "purpose": "banner"}]}, "未知用途"),
            ({"images": [{"file": "a.jpg", "purpose": "detail"}, {"file": "b.jpg", "purpose": "detail"}]}, "主图"),
        ]
        for reply, message in cases:
            with self.assertRaises(ValueError) as ctx:
                normalize_reply(reply, raw, ["蓝色"])
            self.assertIn(message, str(ctx.exception))

    def test_spec_color_rules(self):
        reply = {"images": [{"file": "a.jpg", "purpose": "main"},
                            {"file": "s.jpg", "purpose": "spec"}]}
        self.assertEqual(normalize_reply(reply, ["a.jpg", "s.jpg"], ["蓝色"])["spec_colors"],
                         {"s.jpg": "蓝色"})
        with self.assertRaises(ValueError):
            normalize_reply(reply, ["a.jpg", "s.jpg"], ["蓝色", "黑色"])
        with self.assertRaises(ValueError):
            normalize_reply({"images": [{"file": "a.jpg", "purpose": "main"},
                                        {"file": "s.jpg", "purpose": "spec", "color": "绿色"}]},
                            ["a.jpg", "s.jpg"], ["蓝色"])

    def test_chinese_purpose_names_accepted(self):
        out = normalize_reply({"images": [{"file": "a.jpg", "purpose": "主图"},
                                          {"file": "b.jpg", "purpose": "未识别"}]},
                              ["a.jpg", "b.jpg"], [])
        self.assertEqual(out["purposes"], {"a.jpg": "main", "b.jpg": "unknown"})


if __name__ == "__main__":
    unittest.main()
