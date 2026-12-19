#!/usr/bin/env python3
"""End-to-end tests for api_draft orchestrator with injected CLI/Base/uploader doubles."""
import copy
import json
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

from PIL import Image

import api_compare
import api_draft
import api_payload
import doudian_cli
import test_api_compare
import test_api_payload as tp

PRODUCT_ID = '3860049392476226009'


def make_style(**over):
    s = copy.deepcopy(tp.style())
    s.update({'title': tp.OPTIONS['title'], 'product_rid': 'reczz28hxl2fsan3', 'category': '服装 > 女装 > 卫衣',
              'draft_state': '未开始', 'draft_id': None, 'shop': '测试店'})
    s['facts']['包邮'] = tp.fact('包邮')
    s.update(over)
    return s


CATEGORY_TREE = {
    0: [{'id': 1000003282, 'name': '服装', 'is_leaf': False}],
    1000003282: [{'id': 1000003285, 'name': '女装', 'is_leaf': False}],
    1000003285: [{'id': 1000003351, 'name': '卫衣', 'is_leaf': True}],
}


class FakeCli:
    def __init__(self, add_error=None, detail_error=None, template_error=None, existing_detail=None,
                 mutate_detail=None, product_id=PRODUCT_ID, schema_error=None, detail_none=False):
        self.add_error, self.detail_error, self.template_error = add_error, detail_error, template_error
        self.schema_error = schema_error
        self.existing_detail = existing_detail
        self.mutate_detail = mutate_detail
        self.detail_none = detail_none
        self.product_id = product_id
        self.calls = []
        self.add_payload = None
        self.add_dry_run = None
        self.created = False

    def api(self, method, path, data=None, *, dry_run=False):
        self.calls.append((method, path, copy.deepcopy(data), dry_run))
        if path == '/shop/getShopCategory':
            return copy.deepcopy(CATEGORY_TREE.get(int(data['cid']), []))
        if path == '/product/getCatePropertyV2':
            if self.schema_error:
                raise self.schema_error
            return copy.deepcopy(tp.SCHEMA)
        if path == '/product/getProductUpdateRule':
            return copy.deepcopy(tp.RULE)
        if path == '/brand/list':
            return {'auth_brand_list': [], 'brand_list': [{'brand_id': 1054236641, 'name_en': 'ANGE QUYANG'}]}
        if path == '/freightTemplate/list':
            return {'List': [{'template': {'id': 0}}]}
        if path == '/product/createComponentTemplateV2':
            if self.template_error:
                raise self.template_error
            return {'template_id': '7720105927739654426'}
        if path == '/product/addV2':
            if self.add_error:
                raise self.add_error
            self.add_payload, self.add_dry_run = data, dry_run
            if not dry_run:
                self.created = True
            return {'product_id': self.product_id}
        if path == '/product/detail':
            if self.detail_error:
                raise self.detail_error
            if not self.created and data.get('product_id') == (self.existing_detail or {}).get('product_id'):
                return self.existing_detail
            if self.detail_none:
                return None
            d = test_api_compare.readback(self.add_payload)
            if self.mutate_detail:
                self.mutate_detail(d)
            return d
        raise AssertionError(f'unexpected api {method} {path}')

    def paths(self):
        return [c[1] for c in self.calls]


class FakeUploader:
    def __init__(self):
        self.calls = []

    def url_for(self, path):
        self.calls.append(str(path))
        return f'https://p3-aio.ecombdimg.com/obj/ecom-shop-material/jpeg_m_{Path(path).stem}_sx_1_www100-100'


class Updater:
    def __init__(self):
        self.calls = []

    def __call__(self, rid, fields):
        self.calls.append((rid, copy.deepcopy(fields)))


class ApiDraftTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.folder = Path(self.tmp.name) / 'wt1'
        self.folder.mkdir()
        files = {'main': ('03_成图/主图/1.png', (100, 100)),
                 'main_3_4': ('03_成图/主图3x4/1.png', (75, 100)),
                 'white_bg': ('03_成图/白底图/1.png', (100, 100)),
                 'detail': ('03_成图/细节图/1.png', (700, 700)),
                 'spec': ('03_成图/规格图/蓝色.png', (100, 100))}
        for rel, size in files.values():
            p = self.folder / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            Image.new('RGB', size, (200, 200, 200)).save(p)
        self.plan = {
            'main': [files['main'][0]], 'main_3_4': [files['main_3_4'][0]],
            'white_bg': [files['white_bg'][0]], 'detail': [files['detail'][0]],
            'spec_by_color': {'蓝色': files['spec'][0]}, 'care': [],
        }
        self.write_plan(self.plan)

    def tearDown(self):
        self.tmp.cleanup()

    def write_plan(self, plan):
        p = self.folder / '02_图片处理' / '01_识别' / 'media-plan.json'
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(plan, ensure_ascii=False), encoding='utf-8')

    def deps(self, cli, style=None, updater=None, uploader=None, **extra):
        style = style or make_style()
        d = {
            'cli': cli,
            'load_styles': lambda tok, tables, code, rerun: [copy.deepcopy(style)],
            'updater': updater or Updater(),
            'uploader_factory': (lambda c, path: uploader) if uploader is not None else (lambda c, path: FakeUploader()),
            'config': {'mobile': '40012345', 'freight_template_id': None},
            'cache_dir': Path(self.tmp.name) / 'cache',
        }
        d.update(extra)
        return d

    def test_create_draft_happy_path(self):
        cli, up = FakeCli(), Updater()
        result = api_draft.run('wt1', str(self.folder), base_token='tok', deps=self.deps(cli, updater=up))
        self.assertTrue(result['ok'])
        self.assertEqual(result['draft_id'], PRODUCT_ID)
        self.assertEqual(result['base_state'], '草稿已保存')
        p = cli.add_payload
        self.assertEqual(p['name'], tp.OPTIONS['title'])
        self.assertEqual(p['pic'], 'https://p3-aio.ecombdimg.com/obj/ecom-shop-material/jpeg_m_1_sx_1_www100-100')
        self.assertEqual(p['spec_pic'], 'https://p3-aio.ecombdimg.com/obj/ecom-shop-material/jpeg_m_蓝色_sx_1_www100-100')
        self.assertEqual(p['specs'], '颜色分类|蓝色^尺码大小|XS,S')
        self.assertEqual(p['standard_brand_id'], 1054236641)
        self.assertEqual(p['freight_id'], 0)
        self.assertEqual(p['size_info_template_id'], 7720105927739654426)
        self.assertNotIn('outer_product_id', p)
        self.assertEqual([c[0] for c in up.calls], ['reczz28hxl2fsan3'] * 3)
        self.assertEqual(up.calls[0][1], {'草稿状态': '填充中', '阻塞原因': '', '字段差异摘要': ''})
        self.assertEqual(up.calls[1][1], {'草稿ID': PRODUCT_ID})
        self.assertEqual(up.calls[2][1]['草稿状态'], '草稿已保存')
        self.assertEqual(up.calls[2][1]['字段差异摘要'], '无差异')
        self.assertEqual(up.calls[2][1]['草稿ID'], PRODUCT_ID)
        log = json.loads(Path(result['log_path']).read_text(encoding='utf-8'))
        self.assertEqual(log['draft_id'], PRODUCT_ID)
        self.assertEqual(len(log['images']['main'][0]['sha256']), 64)
        self.assertEqual(log['size_info_template_id'], '7720105927739654426')

    def test_template_id_cached_across_runs(self):
        cli1 = FakeCli()
        api_draft.run('wt1', str(self.folder), base_token='tok', deps=self.deps(cli1))
        cli2 = FakeCli()
        api_draft.run('wt1', str(self.folder), base_token='tok', deps=self.deps(cli2))
        self.assertNotIn('/product/createComponentTemplateV2', cli2.paths())
        self.assertEqual(cli2.add_payload['size_info_template_id'], 7720105927739654426)

    def test_dry_run_no_uploads_no_base_writes(self):
        cli, up = FakeCli(), Updater()

        def no_uploader(c, path):
            raise AssertionError('dry-run must not upload materials')
        result = api_draft.run('wt1', str(self.folder), base_token='tok', dry_run=True,
                               deps=self.deps(cli, updater=up, uploader_factory=no_uploader))
        self.assertTrue(result['ok'])
        self.assertTrue(result['dry_run'])
        self.assertIsNone(result['draft_id'])
        self.assertEqual(up.calls, [])
        self.assertTrue(cli.add_dry_run)
        self.assertIn('dry-run.invalid', cli.add_payload['pic'])
        self.assertFalse((self.folder / '02_图片处理' / '01_识别' / 'api-state.json').exists())
        self.assertTrue(Path(result['log_path']).exists())

    def test_permission_denied_marks_blocked(self):
        cli = FakeCli(add_error=doudian_cli.CliError('权限不足', exit_code=1,
                                                      code='isv.app-permissions-insufficient', body={}))
        up = Updater()
        with self.assertRaises(api_draft.DraftError) as cm:
            api_draft.run('wt1', str(self.folder), base_token='tok', deps=self.deps(cli, updater=up))
        self.assertIn('addV2 失败', str(cm.exception))
        self.assertEqual(up.calls[0][1], {'草稿状态': '填充中', '阻塞原因': '', '字段差异摘要': ''})
        self.assertEqual(up.calls[-1][1]['草稿状态'], '阻塞')
        self.assertIn('权限不足', up.calls[-1][1]['阻塞原因'])
        self.assertNotIn('草稿ID', up.calls[-1][1])

    def test_add_timeout_marks_unknown(self):
        cli = FakeCli(add_error=doudian_cli.CliError('timeout', exit_code=124))
        up = Updater()
        with self.assertRaises(api_draft.DraftError) as cm:
            api_draft.run('wt1', str(self.folder), base_token='tok', deps=self.deps(cli, updater=up))
        self.assertIn('结果未知', str(cm.exception))
        self.assertEqual(up.calls[-1][1], {'草稿状态': '未知'})

    def test_add_network_error_marks_unknown(self):
        cli = FakeCli(add_error=doudian_cli.CliError('connection reset', exit_code=4))
        up = Updater()
        with self.assertRaises(api_draft.DraftError) as cm:
            api_draft.run('wt1', str(self.folder), base_token='tok', deps=self.deps(cli, updater=up))
        self.assertIn('结果未知', str(cm.exception))
        self.assertEqual(up.calls[-1][1], {'草稿状态': '未知'})

    def test_add_auth_error_blocks_with_setup_hint(self):
        cli = FakeCli(add_error=doudian_cli.CliError('token expired', exit_code=3, code='auth_expired', body={}))
        up = Updater()
        with self.assertRaises(api_draft.DraftError) as cm:
            api_draft.run('wt1', str(self.folder), base_token='tok', deps=self.deps(cli, updater=up))
        self.assertIn('addV2 失败', str(cm.exception))
        self.assertIn('setup_credentials.py', str(cm.exception))
        self.assertEqual(up.calls[-1][1]['草稿状态'], '阻塞')
        self.assertIn('setup_credentials.py', up.calls[-1][1]['阻塞原因'])
        self.assertNotIn('草稿ID', up.calls[-1][1])

    def test_read_cli_auth_error_blocks_with_setup_hint(self):
        cli = FakeCli(detail_error=doudian_cli.CliError('unauthorized', exit_code=3))
        style = make_style(draft_id=PRODUCT_ID, draft_state='阻塞')
        up = Updater()
        with self.assertRaises(api_draft.DraftError) as cm:
            api_draft.run('wt1', str(self.folder), base_token='tok', deps=self.deps(cli, style=style, updater=up))
        self.assertIn('setup_credentials.py', str(cm.exception))
        self.assertEqual(up.calls[-1][1]['草稿状态'], '阻塞')

    def test_existing_draft_guard(self):
        style = make_style(draft_id=PRODUCT_ID, draft_state='阻塞')
        existing = {'product_id': PRODUCT_ID, 'draft_status': 1, 'status': 0}
        cli, up = FakeCli(existing_detail=existing), Updater()
        with self.assertRaises(api_draft.DraftError) as cm:
            api_draft.run('wt1', str(self.folder), base_token='tok', allow_rerun=True,
                          deps=self.deps(cli, style=style, updater=up))
        self.assertIn('无公开的草稿删除接口', str(cm.exception))
        self.assertEqual(len(up.calls), 1)
        self.assertEqual(up.calls[0][1]['草稿状态'], '阻塞')
        self.assertIn('无公开的草稿删除接口', up.calls[0][1]['阻塞原因'])
        self.assertNotIn('/product/addV2', cli.paths())
        self.assertNotIn('/product/del', cli.paths())

    def test_existing_draft_never_auto_deleted(self):
        style = make_style(draft_id=PRODUCT_ID, draft_state='草稿已保存')
        existing = {'product_id': PRODUCT_ID, 'draft_status': 4, 'status': 0}
        cli, up = FakeCli(existing_detail=existing), Updater()
        with self.assertRaises(api_draft.DraftError) as cm:
            api_draft.run('wt1', str(self.folder), base_token='tok', allow_rerun=True,
                          deps=self.deps(cli, style=style, updater=up))
        self.assertIn('无公开的草稿删除接口', str(cm.exception))
        self.assertEqual(up.calls[-1][1]['草稿状态'], '阻塞')
        self.assertNotIn('/product/addV2', cli.paths())

    def test_existing_draft_in_review_never_deleted(self):
        style = make_style(draft_id=PRODUCT_ID, draft_state='阻塞')
        existing = {'product_id': PRODUCT_ID, 'draft_status': 2, 'status': 0}
        cli, up = FakeCli(existing_detail=existing), Updater()
        with self.assertRaises(api_draft.DraftError) as cm:
            api_draft.run('wt1', str(self.folder), base_token='tok', allow_rerun=True,
                          deps=self.deps(cli, style=style, updater=up))
        self.assertIn('审核中', str(cm.exception))
        self.assertNotIn('/product/addV2', cli.paths())

    def test_freight_template_pagination(self):
        class FreightCli:
            def __init__(self):
                self.calls = []

            def api(self, method, path, data=None, *, dry_run=False):
                self.calls.append((method, path, copy.deepcopy(data)))
                ids = list(range(100)) if data['page'] == 0 else [100]
                return {'Count': 101, 'List': [{'template': {'id': i}} for i in ids]}

        cli = FreightCli()
        fid = api_draft._freight_id(cli, {'包邮': '不包邮'}, {'freight_template_id': 100})
        self.assertEqual(fid, 100)
        self.assertEqual([c[2] for c in cli.calls], [{'page': 0, 'size': 100}, {'page': 1, 'size': 100}])

    def test_add_gateway_timeout_marks_unknown(self):
        cli = FakeCli(add_error=doudian_cli.CliError(
            '网关超时', exit_code=1, code='dop.service-timeout-error', body={'code': 20001}))
        up = Updater()
        with self.assertRaises(api_draft.DraftError) as cm:
            api_draft.run('wt1', str(self.folder), base_token='tok', deps=self.deps(cli, updater=up))
        self.assertIn('结果未知', str(cm.exception))
        self.assertEqual(up.calls[-1][1], {'草稿状态': '未知'})

    def test_add_exit0_non_json_marks_unknown(self):
        cli = FakeCli(add_error=doudian_cli.CliError(
            'doudian-open-cli 输出不是 JSON: not-json', exit_code=0, raw='not-json'))
        up = Updater()
        with self.assertRaises(api_draft.DraftError) as cm:
            api_draft.run('wt1', str(self.folder), base_token='tok', deps=self.deps(cli, updater=up))
        self.assertIn('结果未知', str(cm.exception))
        self.assertEqual(up.calls[-1][1], {'草稿状态': '未知'})

    def test_add_exit0_json_status_unknown_marks_unknown(self):
        cli = FakeCli(add_error=doudian_cli.CliError(
            'doudian-open-cli 失败(0): bad', exit_code=0, raw='{"ok":false,"message":"bad"}'))
        up = Updater()
        with self.assertRaises(api_draft.DraftError) as cm:
            api_draft.run('wt1', str(self.folder), base_token='tok', deps=self.deps(cli, updater=up))
        self.assertIn('结果未知', str(cm.exception))
        self.assertEqual(up.calls[-1][1], {'草稿状态': '未知'})

    def test_add_exit0_explicit_business_error_is_deterministic_block(self):
        cli = FakeCli(add_error=doudian_cli.CliError(
            '参数错误', exit_code=0, code='isv.app-permissions-insufficient',
            body={'sub_code': 'isv.app-permissions-insufficient'}))
        up = Updater()
        with self.assertRaises(api_draft.DraftError) as cm:
            api_draft.run('wt1', str(self.folder), base_token='tok', deps=self.deps(cli, updater=up))
        self.assertIn('addV2 失败', str(cm.exception))
        self.assertEqual(up.calls[-1][1]['草稿状态'], '阻塞')
        self.assertNotIn('草稿ID', up.calls[-1][1])

    def test_skipped_sku_blocks_before_add(self):
        style = make_style(skipped_skus=['s1: SKU 行缺商品编码，已跳过'])
        cli, up = FakeCli(), Updater()
        with self.assertRaises(api_draft.DraftError) as cm:
            api_draft.run('wt1', str(self.folder), base_token='tok', deps=self.deps(cli, style=style, updater=up))
        self.assertIn('数据缺口', str(cm.exception))
        self.assertIn('商品编码', str(cm.exception))
        self.assertNotIn('/product/addV2', cli.paths())
        self.assertEqual(up.calls[-1][1]['草稿状态'], '阻塞')
        self.assertIn('商品编码', up.calls[-1][1]['阻塞原因'])

    def test_skipped_fact_blocks_before_add(self):
        style = make_style(skipped_facts=['r1: 字段「面料材质」值无法解析（成分合计不为100%），已跳过'])
        cli, up = FakeCli(), Updater()
        with self.assertRaises(api_draft.DraftError) as cm:
            api_draft.run('wt1', str(self.folder), base_token='tok', deps=self.deps(cli, style=style, updater=up))
        self.assertIn('面料材质', str(cm.exception))
        self.assertNotIn('/product/addV2', cli.paths())
        self.assertEqual(up.calls[-1][1]['草稿状态'], '阻塞')

    def test_job_gaps_block_before_add(self):
        for mutate, needle in (
            (lambda s: s['facts'].pop('身高'), '身高'),
            (lambda s: s['facts'].__setitem__('图案', tp.fact(['不存在'])), '图案'),
            (lambda s: s['facts'].pop('首次上新现货发货时间'), '首次上新现货发货时间'),
        ):
            style = make_style()
            mutate(style)
            cli, up = FakeCli(), Updater()
            with self.assertRaises(api_draft.DraftError) as cm:
                api_draft.run('wt1', str(self.folder), base_token='tok', deps=self.deps(cli, style=style, updater=up))
            self.assertIn('数据缺口', str(cm.exception))
            self.assertIn(needle, str(cm.exception))
            self.assertNotIn('/product/addV2', cli.paths())
            self.assertEqual(up.calls[-1][1]['草稿状态'], '阻塞')

    def test_template_payload_error_blocks_with_draft_id_not_stuck(self):
        cli, up = FakeCli(), Updater()
        with mock.patch.object(api_payload, 'build_size_template',
                               side_effect=api_payload.PayloadError('类目尺码表基本维度不足')):
            result = api_draft.run('wt1', str(self.folder), base_token='tok', deps=self.deps(cli, updater=up))
        self.assertFalse(result['ok'])
        self.assertEqual(result['base_state'], '阻塞')
        self.assertEqual(result['draft_id'], PRODUCT_ID)
        self.assertEqual(result['failed'][0]['field'], '尺码表')
        last = up.calls[-1][1]
        self.assertEqual(last['草稿状态'], '阻塞')
        self.assertEqual(last['草稿ID'], PRODUCT_ID)
        self.assertIn('尺码表', last['阻塞原因'])

    def test_template_malformed_attribute_error_not_stuck(self):
        cli, up = FakeCli(), Updater()
        with mock.patch.object(api_payload, 'build_size_template', side_effect=AttributeError('bad fact')):
            result = api_draft.run('wt1', str(self.folder), base_token='tok', deps=self.deps(cli, updater=up))
        self.assertEqual(result['base_state'], '阻塞')
        self.assertEqual(result['draft_id'], PRODUCT_ID)
        self.assertEqual(result['failed'][0]['field'], '尺码表')
        self.assertEqual(up.calls[-1][1]['草稿状态'], '阻塞')
        self.assertEqual(up.calls[-1][1]['草稿ID'], PRODUCT_ID)

    def test_state_save_oserror_after_template_blocks_with_draft_id(self):
        cli, up = FakeCli(), Updater()
        with mock.patch.object(api_draft, '_save_state', side_effect=OSError('disk full')):
            result = api_draft.run('wt1', str(self.folder), base_token='tok', deps=self.deps(cli, updater=up))
        self.assertFalse(result['ok'])
        self.assertEqual(result['base_state'], '阻塞')
        self.assertEqual(result['draft_id'], PRODUCT_ID)
        self.assertEqual(result['failed'][0]['field'], '尺码表')
        self.assertEqual(up.calls[-1][1]['草稿状态'], '阻塞')
        self.assertEqual(up.calls[-1][1]['草稿ID'], PRODUCT_ID)

    def test_compare_unexpected_error_blocks_with_draft_id(self):
        cli, up = FakeCli(), Updater()
        with mock.patch.object(api_compare, 'compare', side_effect=AttributeError('bad detail')):
            result = api_draft.run('wt1', str(self.folder), base_token='tok', deps=self.deps(cli, updater=up))
        self.assertFalse(result['ok'])
        self.assertEqual(result['base_state'], '阻塞')
        self.assertEqual(result['draft_id'], PRODUCT_ID)
        self.assertTrue(any(f['field'] == '回读比对' for f in result['failed']))
        self.assertEqual(up.calls[-1][1]['草稿状态'], '阻塞')
        self.assertEqual(up.calls[-1][1]['草稿ID'], PRODUCT_ID)

    def test_unexpected_uploader_error_after_begin_fill_does_not_stay_filling(self):
        class BrokenUploader:
            def url_for(self, path):
                raise AttributeError('broken uploader')
        cli, up = FakeCli(), Updater()
        with self.assertRaises(api_draft.DraftError):
            api_draft.run('wt1', str(self.folder), base_token='tok',
                          deps=self.deps(cli, updater=up, uploader=BrokenUploader()))
        self.assertEqual(up.calls[-1][1]['草稿状态'], '阻塞')
        self.assertNotIn('/product/addV2', cli.paths())

    def test_missing_mobile_blocks_before_add(self):
        cli, up = FakeCli(), Updater()
        with self.assertRaises(api_draft.DraftError) as cm:
            api_draft.run('wt1', str(self.folder), base_token='tok',
                          deps=self.deps(cli, updater=up, config={'mobile': '', 'freight_template_id': None}))
        self.assertIn('mobile', str(cm.exception))
        self.assertNotIn('/product/addV2', cli.paths())
        self.assertEqual(up.calls[-1][1]['草稿状态'], '阻塞')

    def test_image_check_failure_blocks_before_platform_calls(self):
        plan = dict(self.plan, spec_by_color={})
        self.write_plan(plan)
        cli, up = FakeCli(), Updater()
        with self.assertRaises(api_draft.DraftError) as cm:
            api_draft.run('wt1', str(self.folder), base_token='tok', deps=self.deps(cli, updater=up))
        self.assertIn('规格图缺 蓝色', str(cm.exception))
        self.assertNotIn('/product/addV2', cli.paths())
        self.assertNotIn('/product/createComponentTemplateV2', cli.paths())
        self.assertEqual(up.calls[-1][1]['草稿状态'], '阻塞')
        self.assertIn('图片校验未通过', up.calls[-1][1]['阻塞原因'])

    def test_category_path_resolved_from_live_tree(self):
        cli, up = FakeCli(), Updater()
        result = api_draft.run('wt1', str(self.folder), base_token='tok', deps=self.deps(cli, updater=up))
        self.assertTrue(result['ok'])
        tree_calls = [c[2]['cid'] for c in cli.calls if c[1] == '/shop/getShopCategory']
        self.assertEqual(tree_calls, [0, 1000003282, 1000003285])

    def test_reuses_a_stage_live_catalog_cache(self):
        cache = Path(self.tmp.name) / 'cache'
        seed_cli = FakeCli()
        cat = api_draft.live_catalog.LiveCatalog(cli=seed_cli, cache_dir=cache)
        self.assertEqual(cat.resolve_path('服装 > 女装 > 卫衣'), 1000003351)
        cat.schema(1000003351)
        cat.update_rule(1000003351)
        cli, up = FakeCli(), Updater()
        result = api_draft.run('wt1', str(self.folder), base_token='tok', deps=self.deps(cli, updater=up))
        self.assertTrue(result['ok'])
        for path in ('/shop/getShopCategory', '/product/getCatePropertyV2', '/product/getProductUpdateRule'):
            self.assertNotIn(path, cli.paths())

    def test_category_api_results_cached_across_runs(self):
        cli1 = FakeCli()
        api_draft.run('wt1', str(self.folder), base_token='tok', deps=self.deps(cli1))
        cli2 = FakeCli()
        api_draft.run('wt1', str(self.folder), base_token='tok', deps=self.deps(cli2))
        for path in ('/shop/getShopCategory', '/product/getCatePropertyV2', '/product/getProductUpdateRule'):
            self.assertNotIn(path, cli2.paths())

    def test_numeric_category_id_skips_live_tree(self):
        style = make_style()
        style['facts']['类目'] = tp.fact('1000003351')
        cli, up = FakeCli(), Updater()
        result = api_draft.run('wt1', str(self.folder), base_token='tok', deps=self.deps(cli, style=style, updater=up))
        self.assertTrue(result['ok'])
        self.assertNotIn('/shop/getShopCategory', cli.paths())

    def test_category_path_not_found_blocks_before_add(self):
        style = make_style(category='服装 > 女装 > 不存在')
        cli, up = FakeCli(), Updater()
        with self.assertRaises(api_draft.DraftError) as cm:
            api_draft.run('wt1', str(self.folder), base_token='tok', deps=self.deps(cli, style=style, updater=up))
        self.assertIn('服装 > 女装 > 不存在', str(cm.exception))
        self.assertNotIn('/product/addV2', cli.paths())
        self.assertEqual(up.calls[-1][1]['草稿状态'], '阻塞')

    def test_live_schema_read_error_blocks(self):
        cli = FakeCli(schema_error=doudian_cli.CliError('权限不足', exit_code=1,
                                                       code='isv.app-permissions-insufficient', body={}))
        up = Updater()
        with self.assertRaises(api_draft.DraftError) as cm:
            api_draft.run('wt1', str(self.folder), base_token='tok', deps=self.deps(cli, updater=up))
        self.assertIn('读取平台类目/品牌信息失败', str(cm.exception))
        self.assertNotIn('/product/addV2', cli.paths())
        self.assertEqual(up.calls[-1][1]['草稿状态'], '阻塞')

    def test_readback_diff_marks_blocked_with_diff_id(self):
        def mutate(d):
            d['spec_prices'][0]['price'] = 1
        cli, up = FakeCli(mutate_detail=mutate), Updater()
        result = api_draft.run('wt1', str(self.folder), base_token='tok', deps=self.deps(cli, updater=up))
        self.assertFalse(result['ok'])
        self.assertEqual(result['base_state'], '阻塞')
        self.assertTrue(any(x['field'] == 'spec_prices:wt101:price' for x in result['diffs']))
        last = up.calls[-1][1]
        self.assertEqual(last['草稿状态'], '阻塞')
        self.assertEqual(last['草稿ID'], PRODUCT_ID)
        self.assertIn('spec_prices:wt101:price', last['字段差异摘要'])
        self.assertIn('差异', last['阻塞原因'])

    def test_size_template_permission_failure_keeps_draft_with_failed_field(self):
        cli = FakeCli(template_error=doudian_cli.CliError('无权限', exit_code=1,
                                                          code='isv.app-permissions-insufficient', body={}))
        up = Updater()
        result = api_draft.run('wt1', str(self.folder), base_token='tok', deps=self.deps(cli, updater=up))
        self.assertFalse(result['ok'])
        self.assertEqual(result['draft_id'], PRODUCT_ID)
        self.assertNotIn('size_info_template_id', cli.add_payload)
        self.assertEqual(result['failed'][0]['field'], '尺码表')
        self.assertEqual(result['base_state'], '阻塞')
        last = up.calls[-1][1]
        self.assertEqual(last['草稿状态'], '阻塞')
        self.assertEqual(last['草稿ID'], PRODUCT_ID)
        self.assertIn('尺码表', last['阻塞原因'])

    def test_readback_failure_keeps_draft_id_as_blocked(self):
        cli = FakeCli(detail_error=doudian_cli.CliError('detail timeout', exit_code=124))
        up = Updater()

        # guard detail is not called (no existing draft); readback detail fails
        result = api_draft.run('wt1', str(self.folder), base_token='tok', deps=self.deps(cli, updater=up))
        self.assertFalse(result['ok'])
        self.assertEqual(result['draft_id'], PRODUCT_ID)
        self.assertEqual(result['failed'][0]['field'], '回读')
        self.assertEqual(up.calls[-1][1]['草稿状态'], '阻塞')
        self.assertEqual(up.calls[-1][1]['草稿ID'], PRODUCT_ID)
        self.assertEqual(up.calls[-1][1]['字段差异摘要'], '未回读')

    def test_readback_none_is_not_reported_as_saved(self):
        cli, up = FakeCli(detail_none=True), Updater()
        result = api_draft.run('wt1', str(self.folder), base_token='tok', deps=self.deps(cli, updater=up))
        self.assertFalse(result['ok'])
        self.assertEqual(result['base_state'], '阻塞')
        self.assertEqual(result['draft_id'], PRODUCT_ID)
        self.assertEqual(result['failed'][0]['field'], '回读')
        self.assertEqual(up.calls[-1][1]['草稿状态'], '阻塞')
        self.assertEqual(up.calls[-1][1]['草稿ID'], PRODUCT_ID)
        self.assertEqual(up.calls[-1][1]['字段差异摘要'], '未回读')


class StatePersistenceTest(unittest.TestCase):
    def test_size_template_cache_merges_concurrent_style_entries(self):
        ids = {'S1': '101', 'S2': '202'}
        with tempfile.TemporaryDirectory() as tmp:
            state = Path(tmp) / 'api-state.json'
            state.write_text(json.dumps({'size_templates': {'OLD': '9'}}), encoding='utf-8')
            barrier = threading.Barrier(2)

            class TemplateCli:
                def api(self, method, path, data=None, **kw):
                    barrier.wait(timeout=5)
                    return {'template_id': ids[data['style']]}

            failures = []

            def worker(code):
                try:
                    failed = []
                    api_draft._size_template_id(TemplateCli(), {}, None, {}, code, state, failed, False)
                    if failed:
                        failures.append((code, failed))
                except Exception as exc:  # noqa: BLE001
                    failures.append((code, repr(exc)))

            with mock.patch.object(api_payload, 'build_size_template',
                                   side_effect=lambda job, cat, rule, code: {'style': code}):
                threads = [threading.Thread(target=worker, args=(code,)) for code in ('S1', 'S2')]
                for thread in threads:
                    thread.start()
                for thread in threads:
                    thread.join(timeout=10)
            self.assertFalse([thread for thread in threads if thread.is_alive()])
            self.assertEqual(failures, [])
            saved = json.loads(state.read_text(encoding='utf-8'))
            self.assertEqual(saved['size_templates'], {'OLD': '9', 'S1': '101', 'S2': '202'})

    def test_state_and_log_atomic_writes_keep_old_on_failure_and_clean_temp(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            state_path = root / 'api-state.json'
            state_path.write_text('{"old": 1}', encoding='utf-8')
            log_dir = root / '05_日志'
            log_dir.mkdir()
            log_path = log_dir / 'wt1.json'
            log_path.write_text('{"old": 2}', encoding='utf-8')
            with mock.patch('os.replace', side_effect=OSError('disk full')):
                with self.assertRaises(OSError):
                    api_draft._save_state(state_path, {'new': 1})
                with self.assertRaises(OSError):
                    api_draft._write_log(root, 'wt1', {'new': 2})
            self.assertEqual(state_path.read_text(encoding='utf-8'), '{"old": 1}')
            self.assertEqual(log_path.read_text(encoding='utf-8'), '{"old": 2}')
            leftovers = [p for p in root.rglob('*') if p.is_file() and p.name.endswith('.tmp')]
            self.assertEqual(leftovers, [])


if __name__ == '__main__':
    unittest.main()
