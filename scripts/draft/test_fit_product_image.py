#!/usr/bin/env python3
"""保真尺寸适配的透明通道合成与源文件校验测试。"""
import hashlib
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from PIL import Image

import fit_product_image as fpi


class FitProductImageTest(unittest.TestCase):
    def _dir(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        return Path(tmp.name)

    def test_transparent_rgba_uses_white_background_not_black(self):
        root = self._dir()
        src = root / 'src.png'
        out = root / 'out.jpg'
        im = Image.new('RGBA', (40, 20), (0, 0, 0, 0))
        for x in range(15, 25):
            for y in range(5, 15):
                im.putpixel((x, y), (220, 20, 20, 255))
        im.save(src, 'PNG')
        res = fpi.adapt(src, out, side=40)
        self.assertEqual(res['output_size'], [40, 40])
        with Image.open(out) as saved:
            rgb = saved.convert('RGB')
            self.assertEqual(rgb.size, (40, 40))
            corner = rgb.getpixel((0, 0))
            self.assertTrue(all(c > 240 for c in corner), corner)
            center = rgb.getpixel((20, 20))
            self.assertGreater(center[0], 180)
            self.assertLess(center[1], 80)
        self.assertEqual(set(root.iterdir()), {src, out})
        self.assertEqual(res['output_sha256'], hashlib.sha256(out.read_bytes()).hexdigest())

    def test_fully_transparent_source_becomes_white(self):
        root = self._dir()
        src = root / 'src.png'
        out = root / 'out.jpg'
        Image.new('RGBA', (12, 8), (0, 0, 0, 0)).save(src, 'PNG')
        fpi.adapt(src, out, side=16)
        with Image.open(out) as saved:
            corner = saved.convert('RGB').getpixel((0, 0))
            self.assertTrue(all(c > 240 for c in corner), corner)

    def test_existing_output_rejected(self):
        root = self._dir()
        src = root / 'src.png'
        out = root / 'out.jpg'
        Image.new('RGB', (10, 10), 'red').save(src, 'PNG')
        out.write_bytes(b'keep')
        with self.assertRaises(ValueError):
            fpi.adapt(src, out, side=16)
        self.assertEqual(out.read_bytes(), b'keep')

    def test_changed_source_hash_aborts_without_output_or_temp(self):
        root = self._dir()
        src = root / 'src.png'
        out = root / 'out.jpg'
        Image.new('RGB', (10, 10), 'blue').save(src, 'PNG')
        original_open = Image.open

        def mutating_open(path, *args, **kwargs):
            im = original_open(path, *args, **kwargs)
            im.load()
            Path(path).write_bytes(b'mutated-source')
            return im

        with mock.patch.object(fpi.Image, 'open', side_effect=mutating_open):
            with self.assertRaises(ValueError):
                fpi.adapt(src, out, side=16)
        self.assertFalse(out.exists())
        self.assertEqual(set(root.iterdir()), {src})


if __name__ == '__main__':
    unittest.main()
