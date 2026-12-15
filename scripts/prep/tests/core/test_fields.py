import json
import unittest
from pathlib import Path

from core.fields import build_field_rows, count_gaps

SAMPLE = Path(__file__).resolve().parents[4] / "resources" / "examples" / "field-rules-sample.json"
SPECS = json.loads(SAMPLE.read_text(encoding="utf-8"))["fields"]


def row_of(rows, key):
    return next(r for r in rows if r["字段键"] == key)


class FieldRowsTest(unittest.TestCase):
    def test_filled_row(self):
        cells = {"领型": {"value": "V领", "source": "ERP", "confidence": 0.9, "evidence": "e"}}
        row = row_of(build_field_rows(SPECS, cells), "领型")
        self.assertEqual(
            row,
            {"字段键": "领型", "字段名": "领型", "值": "V领", "来源": "ERP",
             "置信度": 0.9, "必填": True, "状态": "已填", "证据": "e"},
        )

    def test_required_empty_is_gap(self):
        rows = build_field_rows(SPECS[:1], {})
        self.assertEqual(rows[0]["状态"], "缺失")
        self.assertEqual(count_gaps(rows), 1)

    def test_class4_empty_stays_gap(self):
        self.assertEqual(SPECS[1]["klass"], 4)
        rows = build_field_rows(SPECS, {"材质成分": {"value": None, "source": "默认值"}})
        self.assertEqual(row_of(rows, "材质成分")["状态"], "缺失")
        self.assertEqual(row_of(rows, "材质成分")["值"], None)

    def test_optional_empty_is_filled(self):
        row = row_of(build_field_rows(SPECS, {}), "风格")
        self.assertEqual(row["状态"], "已填")
        self.assertFalse(row["必填"])

    def test_pending_cell(self):
        cells = {"领型": {"value": "V领", "source": "看图", "pending": True}}
        rows = build_field_rows(SPECS, cells)
        row = row_of(rows, "领型")
        self.assertEqual(row["状态"], "待确认")
        self.assertIn(row["值"], (None, ""))
        self.assertEqual(count_gaps(rows), 2)  # 待确认 + 材质成分缺失


if __name__ == "__main__":
    unittest.main()
