#!/usr/bin/env python3
"""Synthetic tests for field_fingerprint. No browser or Lark access."""
import importlib.util, json, unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
_spec = importlib.util.spec_from_file_location('field_fingerprint', HERE / 'field_fingerprint.py')
ff = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ff)

SPEC = {'category': 'x', 'fields': [
    {'label': '颜色', 'type': 'select', 'required': True, 'options': ['黑', '白']},
    {'label': '风格', 'type': 'select', 'multi': True, 'required': False, 'options': ['休闲', '通勤']},
    {'label': '备注', 'type': 'text', 'required': False},
    {'label': '面料材质', 'type': 'composition', 'required': True, 'composition': [{'name': 'a'}]},
]}


def page():
    return [
        {'label': '颜色', 'type': 'single', 'required': True, 'options': ['白', '黑']},
        {'label': '风格', 'type': 'multi', 'required': False, 'options': ['通勤', '休闲']},
        {'label': '备注', 'type': 'text', 'required': False, 'options': []},
        {'label': '面料材质', 'type': 'composition', 'required': True, 'options': []},
    ]


class FieldFingerprintTest(unittest.TestCase):
    def test_identical_matches(self):
        r = ff.compare_page(page(), SPEC)
        self.assertEqual(r, {'match': True, 'missing_labels': [], 'unexpected_required': [], 'changed': []})

    def test_order_independent(self):
        self.assertTrue(ff.compare_page(list(reversed(page())), SPEC)['match'])
        spec2 = dict(SPEC, fields=list(reversed(SPEC['fields'])))
        self.assertEqual(ff.field_fingerprint(SPEC), ff.field_fingerprint(spec2))

    def test_missing_label_reported(self):
        r = ff.compare_page(page()[1:], SPEC)
        self.assertFalse(r['match'])
        self.assertEqual(r['missing_labels'], ['颜色'])

    def test_new_required_field_blocks(self):
        p = page() + [{'label': '新必填', 'type': 'text', 'required': True, 'options': []}]
        r = ff.compare_page(p, SPEC)
        self.assertFalse(r['match'])
        self.assertEqual(r['unexpected_required'], ['新必填'])

    def test_new_optional_field_ignored(self):
        p = page() + [{'label': '新选填', 'type': 'text', 'required': False, 'options': []}]
        self.assertTrue(ff.compare_page(p, SPEC)['match'])

    def test_option_added_reported_as_changed(self):
        p = page()
        p[0]['options'] = ['黑', '白', '红']
        r = ff.compare_page(p, SPEC)
        self.assertFalse(r['match'])
        self.assertEqual([c['label'] for c in r['changed']], ['颜色'])

    def test_type_change_reported(self):
        p = page()
        p[2]['type'] = 'single'
        r = ff.compare_page(p, SPEC)
        self.assertFalse(r['match'])
        self.assertEqual(r['changed'][0]['label'], '备注')
        p = page()
        p[0]['type'] = 'multi'  # single -> multi is a change
        self.assertFalse(ff.compare_page(p, SPEC)['match'])

    def test_required_change_reported(self):
        p = page()
        p[0]['required'] = False
        self.assertEqual(ff.compare_page(p, SPEC)['changed'][0]['label'], '颜色')

    def test_type_vocabulary_mapping(self):
        p = page()
        p[0]['type'] = 'search'  # searchable dropdown may be single or multi select
        p[1]['type'] = 'search'
        self.assertTrue(ff.compare_page(p, SPEC)['match'])
        p[2]['type'] = 'search'  # but never a text field
        self.assertFalse(ff.compare_page(p, SPEC)['match'])

    def test_fingerprint_stable_and_changes_with_options(self):
        a = ff.field_fingerprint(SPEC)
        self.assertEqual(a, ff.field_fingerprint(json.loads(json.dumps(SPEC))))
        self.assertEqual(len(a), 16)
        spec2 = json.loads(json.dumps(SPEC))
        spec2['fields'][0]['options'].append('红')
        self.assertNotEqual(a, ff.field_fingerprint(spec2))

    def test_real_rule_files_self_match(self):
        skill_root = HERE.parents[1]
        rule_dirs = [skill_root / 'references' / 'draft' / 'field-rules',
                     skill_root / 'references' / 'prep' / 'field-rules']
        found = 0
        for rule_dir in rule_dirs:
            if not rule_dir.is_dir():
                continue
            files = sorted(rule_dir.glob('*.json'))
            if files:
                found += len(files)
            for f in files:
                spec = json.loads(f.read_text(encoding='utf-8'))
                pg = [{'label': x['label'],
                       'type': 'multi' if x.get('multi') else ('single' if x['type'] == 'select' else x['type']),
                       'required': x['required'], 'options': x.get('options', [])} for x in spec['fields']]
                self.assertTrue(ff.compare_page(pg, spec)['match'], f.name)
        self.assertGreater(found, 0)


if __name__ == '__main__':
    unittest.main()
