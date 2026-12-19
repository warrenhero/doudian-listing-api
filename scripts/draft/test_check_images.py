import os
import re
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_images


def make(directory, name, size, mode='RGB'):
    path = Path(directory) / name
    Image.new(mode, size, 'white').save(path)
    return str(path)


class CheckImagesTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)

    def job(self, **images):
        return {'images': images}

    def test_square_main_passes(self):
        main = make(self.dir.name, 'main.jpg', (1000, 1000))
        self.assertEqual(check_images.check(self.job(main=[main])), {
            'ok': True, 'checked': 1, 'counts': {'main': 1}, 'issues': []})

    def test_three_by_two_main_fails(self):
        # 2026-12-04 实测：3:2 原片当主图，平台只收 3/5 并提示比例不符合要求
        main = make(self.dir.name, 'main.jpg', (600, 400))
        result = check_images.check(self.job(main=[main]))
        self.assertFalse(result['ok'])
        self.assertIn('非 1:1（600x400）', result['issues'][0]['issue'])

    def test_white_bg_must_be_square(self):
        white = make(self.dir.name, 'white.jpg', (1200, 800))
        result = check_images.check(self.job(white_bg=[white]))
        self.assertFalse(result['ok'])
        self.assertEqual(result['issues'][0]['role'], 'white_bg')

    def test_three_by_four_passes(self):
        # 3:4 主图提前备好成品，不再由平台智能裁剪生成
        shot = make(self.dir.name, '34.jpg', (900, 1200))
        self.assertTrue(check_images.check(self.job(main_3_4=[shot]))['ok'])

    def test_three_by_four_rejects_square(self):
        shot = make(self.dir.name, '34.jpg', (1200, 1200))
        result = check_images.check(self.job(main_3_4=[shot]))
        self.assertFalse(result['ok'])
        self.assertIn('非 3:4（1200x1200）', result['issues'][0]['issue'])

    def test_detail_within_limits_passes(self):
        detail = make(self.dir.name, 'd.jpg', (1200, 2000))
        self.assertTrue(check_images.check(self.job(detail=[detail]))['ok'])

    def test_detail_narrow_and_too_tall_fails(self):
        narrow = make(self.dir.name, 'n.jpg', (600, 1800))
        tall = make(self.dir.name, 't.jpg', (1000, 2100))
        result = check_images.check(self.job(detail=[narrow, tall]))
        self.assertFalse(result['ok'])
        self.assertEqual(len(result['issues']), 2)

    def test_image_over_3mb_fails(self):
        big = Path(self.dir.name) / 'big.jpg'
        # 纯白 JPEG 会被压到几十 KB；用随机像素保证文件真的超过素材中心 3MB 上限。
        big.write_bytes(b'')
        noise = Image.frombytes('RGB', (1290, 2000), os.urandom(1290 * 2000 * 3))
        noise.save(big, quality=100, subsampling=0)
        self.assertGreaterEqual(big.stat().st_size, check_images.MATERIAL_MAX_BYTES)
        result = check_images.check(self.job(detail=[str(big)]))
        self.assertFalse(result['ok'])
        self.assertRegex(result['issues'][0]['issue'],
                         r'^文件 \d+(?:\.\d+)?MiB 不满足素材中心单张 <3MiB 上限$')
        main_result = check_images.check(self.job(main=[str(big)]))
        self.assertTrue(any(re.search(r'文件 \d+(?:\.\d+)?MiB 不满足素材中心单张 <3MiB 上限', i['issue'])
                            for i in main_result['issues']))

    def test_new_derived_and_wash_label_roles(self):
        # 规则 2.4：细节图3x4 / 模特尺码图3x4 走 3:4，水洗标走 1:1
        detail = make(self.dir.name, 'd34.jpg', (900, 1200))
        size = make(self.dir.name, 'm34.jpg', (750, 1000))
        wash = make(self.dir.name, 'w.jpg', (1200, 1200))
        self.assertTrue(check_images.check(self.job(
            detail_3_4=[detail], model_size_3_4=[size], wash_label=[wash]))['ok'])

    def test_derived_square_rejected_and_wash_label_off_square(self):
        square = make(self.dir.name, 's.jpg', (1200, 1200))
        off = make(self.dir.name, 'w.jpg', (1200, 900))
        result = check_images.check(self.job(detail_3_4=[square], wash_label=[off]))
        self.assertFalse(result['ok'])
        self.assertIn('非 3:4', result['issues'][0]['issue'])
        self.assertIn('非 1:1', result['issues'][1]['issue'])

    def test_missing_file_reported(self):
        result = check_images.check(self.job(main=[str(Path(self.dir.name) / 'nope.jpg')]))
        self.assertFalse(result['ok'])
        self.assertEqual(result['issues'][0]['issue'], '文件不存在')

    def test_archive_and_unknown_roles_are_size_checked(self):
        detail34 = make(self.dir.name, 'd34.jpg', (900, 1200))
        size34 = make(self.dir.name, 'm34.jpg', (750, 1000))
        wash = make(self.dir.name, 'w.jpg', (1200, 1200))
        extra = make(self.dir.name, 'extra.png', (100, 100))
        with mock.patch.object(check_images, 'MATERIAL_MAX_BYTES', 1):
            result = check_images.check(self.job(
                detail_3_4=[detail34], model_size_3_4=[size34], wash_label=[wash], extra=[extra]))
        self.assertFalse(result['ok'])
        self.assertEqual({i['role'] for i in result['issues']},
                         {'detail_3_4', 'model_size_3_4', 'wash_label', 'extra'})
        for issue in result['issues']:
            self.assertRegex(issue['issue'], r'^文件 \d+(?:\.\d+)?MiB 不满足素材中心单张 <3MiB 上限$')
        self.assertEqual(result['checked'], 4)
        self.assertEqual(result['counts'], {'detail_3_4': 1, 'model_size_3_4': 1,
                                            'wash_label': 1, 'extra': 1})

    def test_spec_by_color_is_size_checked(self):
        blue = make(self.dir.name, 'blue.jpg', (1000, 1000))
        job = {'colors': ['蓝色'], 'images': {'spec_by_color': {'蓝色': blue}}}
        with mock.patch.object(check_images, 'MATERIAL_MAX_BYTES', 1):
            result = check_images.check(job)
        self.assertFalse(result['ok'])
        self.assertEqual(result['issues'][0]['role'], 'spec:蓝色')
        self.assertRegex(result['issues'][0]['issue'],
                         r'^文件 \d+(?:\.\d+)?MiB 不满足素材中心单张 <3MiB 上限$')
        self.assertEqual(result['checked'], 1)
        self.assertEqual(result['counts'], {'spec_by_color': 1})

    def test_exact_limit_is_rejected_and_one_byte_below_passes(self):
        main = make(self.dir.name, 'limit.png', (10, 10))
        size = Path(main).stat().st_size
        with mock.patch.object(check_images, 'MATERIAL_MAX_BYTES', size):
            rejected = check_images.check(self.job(main=[main]))
        self.assertFalse(rejected['ok'])
        self.assertRegex(rejected['issues'][0]['issue'],
                         r'^文件 \d+(?:\.\d+)?MiB 不满足素材中心单张 <3MiB 上限$')
        self.assertEqual((rejected['checked'], rejected['counts']), (1, {'main': 1}))
        with mock.patch.object(check_images, 'MATERIAL_MAX_BYTES', size + 1):
            passed = check_images.check(self.job(main=[main]))
        self.assertEqual(passed, {'ok': True, 'checked': 1, 'counts': {'main': 1}, 'issues': []})

    def test_empty_images_ok(self):
        self.assertEqual(check_images.check(self.job(main=[], detail=[], white_bg=[])),
                         {'ok': True, 'checked': 0, 'counts': {'main': 0, 'detail': 0, 'white_bg': 0}, 'issues': []})


    def test_spec_by_color_must_be_square(self):
        good = make(self.dir.name, 'blue.jpg', (1000, 1000))
        bad = make(self.dir.name, 'black.jpg', (1200, 800))
        job = {'colors': ['蓝色', '黑色'],
               'images': {'spec_by_color': {'蓝色': good, '黑色': bad}}}
        result = check_images.check(job)
        self.assertFalse(result['ok'])
        self.assertEqual(result['issues'][0]['role'], 'spec:黑色')

    def test_empty_spec_by_color_reports_every_color(self):
        # media-plan 生成了空映射（没放规格图）时，新 job 必须逐色报缺，不能整体跳过
        job = {'colors': ['蓝色', '黑色'], 'images': {'spec_by_color': {}}}
        result = check_images.check(job)
        self.assertFalse(result['ok'])
        self.assertEqual([i['issue'] for i in result['issues']], ['规格图缺 蓝色', '规格图缺 黑色'])

    def test_spec_by_color_missing_is_issue(self):
        good = make(self.dir.name, 'blue.jpg', (1000, 1000))
        job = {'colors': ['蓝色', '米白'],
               'images': {'spec_by_color': {'蓝色': good}}}
        result = check_images.check(job)
        self.assertFalse(result['ok'])
        self.assertIn('规格图缺 米白', [i['issue'] for i in result['issues']])


if __name__ == '__main__':
    unittest.main()
