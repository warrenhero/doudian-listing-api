#!/usr/bin/env python3
"""Tests for resolving media-plan.json into absolute local image paths."""
import json
import tempfile
import unittest
from pathlib import Path

import api_media


class ResolveMediaTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        base = Path(self.tmp.name)
        self.folder = base / 'wt1'
        self.common = base / '_通用图'
        for rel in ['03_成图/主图/a.png', '03_成图/细节图/d1.jpg', '03_成图/白底图/w.jpg',
                    '03_成图/主图3x4/a.png', '03_成图/规格图/蓝色-正面.jpg']:
            p = self.folder / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(b'x')
        after = self.common / '售后图' / '有运费险.jpg'
        after.parent.mkdir(parents=True, exist_ok=True)
        after.write_bytes(b'x')
        (self.common / '售后图' / '无运费险.jpg').write_bytes(b'x')

    def plan(self):
        return {
            'main': [{'src': 'folder', 'path': '03_成图/主图/a.png'},
                     {'src': 'details', 'path': '03_成图/细节图/d1.jpg'}],
            'main_3_4': [{'src': 'folder', 'path': '03_成图/主图3x4/a.png'}],
            'detail': [{'src': 'folder', 'path': '03_成图/细节图/d1.jpg'},
                       {'src': 'b_stage', 'role': '售后图', 'by_field': '包邮',
                        'map': {'包邮': '有运费险.jpg', '不包邮': '无运费险.jpg'}}],
            'white_bg': [{'src': 'folder', 'path': '03_成图/白底图/w.jpg'}],
            'care': [{'src': 'shared', 'path': str(self.common / '养护图' / '首页.jpg')}],
            'skipped': [],
        }

    def test_resolves_paths_and_after_sale_placeholder(self):
        out = api_media.resolve_media(self.folder, self.plan(), {'包邮': '包邮'}, ['蓝色'])
        self.assertEqual(out['main'], [str((self.folder / '03_成图/主图/a.png').resolve()),
                                       str((self.folder / '03_成图/细节图/d1.jpg').resolve())])
        self.assertEqual(out['main_3_4'][0], str((self.folder / '03_成图/主图3x4/a.png').resolve()))
        self.assertEqual(out['detail'][0], str((self.folder / '03_成图/细节图/d1.jpg').resolve()))
        self.assertEqual(out['detail'][1], str((self.common / '售后图' / '有运费险.jpg').resolve()))
        self.assertEqual(out['white_bg'], [str((self.folder / '03_成图/白底图/w.jpg').resolve())])
        self.assertTrue(out['detail'][2].endswith('首页.jpg'))
        # legacy plan missing spec_by_color is reconstructed from color-named files
        self.assertEqual(out['spec_by_color'], {'蓝色': str((self.folder / '03_成图/规格图/蓝色-正面.jpg').resolve())})

    def test_not_free_shipping_picks_other_image(self):
        out = api_media.resolve_media(self.folder, self.plan(), {'包邮': '不包邮'}, ['蓝色'])
        self.assertEqual(out['detail'][1], str((self.common / '售后图' / '无运费险.jpg').resolve()))

    def test_missing_after_sale_image_blocks(self):
        (self.common / '售后图' / '有运费险.jpg').unlink()
        with self.assertRaises(api_media.MediaError) as cm:
            api_media.resolve_media(self.folder, self.plan(), {'包邮': '包邮'}, ['蓝色'])
        self.assertIn('售后图', str(cm.exception))

    def test_unknown_free_shipping_value_blocks(self):
        with self.assertRaises(api_media.MediaError):
            api_media.resolve_media(self.folder, self.plan(), {}, ['蓝色'])

    def test_explicit_spec_by_color_is_used_and_relative_resolved(self):
        plan = self.plan()
        plan['spec_by_color'] = {'蓝色': '03_成图/规格图/蓝色-正面.jpg'}
        out = api_media.resolve_media(self.folder, plan, {'包邮': '包邮'}, ['蓝色'])
        self.assertEqual(out['spec_by_color'], {'蓝色': str((self.folder / '03_成图/规格图/蓝色-正面.jpg').resolve())})

    def test_explicit_empty_spec_by_color_is_not_reconstructed(self):
        plan = self.plan()
        plan['spec_by_color'] = {}
        out = api_media.resolve_media(self.folder, plan, {'包邮': '包邮'}, ['蓝色'])
        self.assertEqual(out['spec_by_color'], {})


if __name__ == '__main__':
    unittest.main()
