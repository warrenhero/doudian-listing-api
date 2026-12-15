import unittest

from core.merge import merge_cell

SOURCES = ["人工", "ERP", "水洗标OCR", "看图", "默认值"]


def cell(value, source, conf=None, evidence=""):
    return {"value": value, "source": source, "confidence": conf, "evidence": evidence}


class MergeCellTest(unittest.TestCase):
    def test_manual_never_overwritten(self):
        existing = cell("圆领", "人工")
        for src in ("看图", "ERP"):
            self.assertEqual(merge_cell(existing, cell("V领", src), SOURCES), existing)

    def test_value_without_source_is_manual(self):
        existing = cell("圆领", None)
        for src in ("人工", "ERP", "看图", "默认值"):
            self.assertEqual(merge_cell(existing, cell("V领", src), SOURCES), existing)
        self.assertEqual(merge_cell(cell("圆领", ""), cell("V领", "ERP"), SOURCES), cell("圆领", ""))

    def test_higher_source_replaces(self):
        incoming = cell("V领", "ERP")
        self.assertEqual(merge_cell(cell("圆领", "默认值"), incoming, SOURCES), incoming)

    def test_equal_source_keeps_existing(self):
        existing = cell("圆领", "ERP")
        self.assertEqual(merge_cell(existing, cell("V领", "ERP"), SOURCES), existing)

    def test_empty_existing_takes_incoming(self):
        incoming = cell("V领", "看图")
        self.assertEqual(merge_cell(None, incoming, SOURCES), incoming)
        self.assertEqual(merge_cell(cell(None, None), incoming, SOURCES), incoming)

    def test_unknown_source_is_lowest(self):
        existing = cell("圆领", "默认值")
        self.assertEqual(merge_cell(existing, cell("V领", "未知"), SOURCES), existing)
        incoming = cell("V领", "默认值")
        self.assertEqual(merge_cell(cell("圆领", "未知"), incoming, SOURCES), incoming)


if __name__ == "__main__":
    unittest.main()
