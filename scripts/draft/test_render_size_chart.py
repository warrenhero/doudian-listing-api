#!/usr/bin/env python3
"""render_size_chart.validate numeric validation tests (no font rendering)."""
import importlib.util
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location('render_size_chart', HERE / 'render_size_chart.py')
chart = importlib.util.module_from_spec(spec)
spec.loader.exec_module(chart)


def data(**cell):
    row = {'size': 'S', 'source_ref': 'fixture:chart', 'weight': 95}
    row.update(cell)
    return {'columns': [{'key': 'weight', 'label': '体重', 'unit': '斤'}], 'rows': [row]}


class ValidateTest(unittest.TestCase):
    def test_valid_scalar_and_range_pass(self):
        self.assertTrue(chart.validate(data()))
        self.assertTrue(chart.validate(data(weight=[95, 105])))

    def test_rejects_non_finite_bool_and_non_positive(self):
        bads = [float('nan'), float('inf'), float('-inf'), -1, 0, True, False, '95', None,
                [95, float('nan')], [float('inf'), 105], [True, 105], [95, 0]]
        for bad in bads:
            with self.assertRaises(ValueError, msg=repr(bad)):
                chart.validate(data(weight=bad))

    def test_rejects_reversed_or_malformed_range(self):
        for bad in ([105, 95], [95, 105, 115], []):
            with self.assertRaises(ValueError, msg=repr(bad)):
                chart.validate(data(weight=bad))


if __name__ == '__main__':
    unittest.main()
