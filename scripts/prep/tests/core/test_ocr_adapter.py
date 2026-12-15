import json
import unittest
from pathlib import Path

from core.materials import validate_parts
from core.ocr_adapter import adapt_ocr, extract_json

ROOT = Path(__file__).resolve().parents[4]
SECTION_MAP = json.loads((ROOT / "resources/config/section-map.json").read_text(encoding="utf-8"))
SAMPLE = (ROOT / "resources/examples/washlabel-sample.json").read_text(encoding="utf-8")


def _raw(section, comps, origin=None):
    d = {"sections": [{"section": section, "components": comps}]}
    if origin:
        d["origin"] = origin
    return d


def _c(cn, pct, en=""):
    return {"chinese": cn, "english": en, "percentage": pct}


class AdaptOcrTest(unittest.TestCase):
    def test_sample_adapts(self):
        r = adapt_ocr(SAMPLE, SECTION_MAP)
        self.assertEqual(len(r["parts"]), 2)
        self.assertEqual(r["parts"][0], {"index": 1, "components": [
            {"name": "棉", "percent": 44.6}, {"name": "低弹丝", "percent": 55.4}]})
        self.assertEqual(r["parts"][1], {"index": 2, "components": [
            {"name": "棉", "percent": 65.0}, {"name": "涤纶", "percent": 30.0}, {"name": "氨纶", "percent": 5.0}]})
        self.assertEqual(r["unmapped"], [])
        self.assertTrue(validate_parts({"parts": r["parts"]})["ok"])

    def test_sample_origin_pending_not_returned(self):
        self.assertIsNone(adapt_ocr(SAMPLE, SECTION_MAP)["origin"])

    def test_confirmed_origin_returned(self):
        r = adapt_ocr(_raw("SHELL", [_c("棉", "100%")], {"raw_text": "MADE IN CHINA", "status": "已验证"}), SECTION_MAP)
        self.assertEqual(r["origin"], "MADE IN CHINA")

    def test_rib_is_lining(self):
        r = adapt_ocr(_raw("RIB / 罗纹", [_c("棉", "100%")]), SECTION_MAP)
        self.assertEqual(r["parts"][0]["index"], 2)

    def test_markdown_reply_raises(self):
        md = "| 成分 | 比例 |\n|---|---|\n| 棉 | 44.6% |\n\n以上为识别结果"
        self.assertIsNone(extract_json(md))
        with self.assertRaises(ValueError):
            adapt_ocr(md, SECTION_MAP)

    def test_fenced_json_parsed(self):
        fenced = "```json\n" + SAMPLE + "\n```"
        self.assertEqual(len(adapt_ocr(fenced, SECTION_MAP)["parts"]), 2)
        self.assertIsNotNone(extract_json("说明如下：\n" + SAMPLE + "\n完毕"))

    def test_no_sections_raises(self):
        with self.assertRaises(ValueError):
            adapt_ocr({"foo": 1}, SECTION_MAP)

    def test_unmapped_section_reported(self):
        # 注：brief 的 "HOOD / 帽里" 含「里」，按规则会命中里料，故改用 POCKET / 口袋布
        r = adapt_ocr(_raw("POCKET / 口袋布", [_c("棉", "100%")]), SECTION_MAP)
        self.assertEqual(r["unmapped"], ["POCKET / 口袋布"])
        self.assertEqual(r["parts"], [])

    def test_lining_match_is_whole_word_or_phrase(self):
        for name in ("INTERLINING / 衬布", "POCKET / 口袋里", "TRAINLINING"):
            r = adapt_ocr(_raw(name, [_c("棉", "100%")]), SECTION_MAP)
            self.assertEqual((r["parts"], r["unmapped"]), ([], [name]), name)
        for name in ("里料", "衬里", "LINING", "Lining / 里料", "RIB", "罗纹"):
            r = adapt_ocr(_raw(name, [_c("棉", "100%")]), SECTION_MAP)
            self.assertEqual(r["parts"][0]["index"], 2, name)

    def test_duplicate_index_goes_unmapped_with_warning(self):
        raw = {"sections": [
            {"section": "LINING / 里料", "components": [_c("涤纶", "100%")]},
            {"section": "RIB / 罗纹", "components": [_c("棉", "100%")]},
        ]}
        r = adapt_ocr(raw, SECTION_MAP)
        self.assertEqual(len(r["parts"]), 1)
        self.assertEqual(r["unmapped"], ["RIB / 罗纹"])
        self.assertEqual(len(r["warnings"]), 1)

    def test_bad_percentage_blocks(self):
        r = adapt_ocr(_raw("SHELL / 面料", [_c("棉", "约50%"), _c("涤纶", "50%")]), SECTION_MAP)
        self.assertIsNone(r["parts"][0]["components"][0]["percent"])
        self.assertFalse(validate_parts({"parts": r["parts"]})["ok"])

    def test_name_falls_back_to_english(self):
        r = adapt_ocr(_raw("SHELL", [_c("", "100%", "COTTON")]), SECTION_MAP)
        self.assertEqual(r["parts"][0]["components"][0]["name"], "COTTON")

    def test_unreadable_origin_not_returned(self):
        r = adapt_ocr(_raw("SHELL", [_c("棉", "100%")], {"raw_text": "MADE IN", "status": "待确认"}), SECTION_MAP)
        self.assertIsNone(r["origin"])


if __name__ == "__main__":
    unittest.main()
