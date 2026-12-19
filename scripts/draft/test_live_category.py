#!/usr/bin/env python3
"""Live Doudian schema/rule -> B-stage category rules, without static category dictionaries."""
import copy
import json
import unittest

import api_payload
import fill_plan
import test_api_payload as tp

CID = 1000003351
PATH = '服装 > 女装 > 卫衣'

RULE = copy.deepcopy(tp.RULE)
RULE['component_template_rule']['size_dimensions'] = {
    'useful_dimensions': ['身高(cm)', '体重(斤)', '衣长(cm)'],
    'other_dimensions': ['后衣长(cm)', '袖肥(cm)'],
}


class FakeTreeCli:
    def __init__(self, tree=None):
        self.tree = tree if tree is not None else {
            0: [{'id': 1000003282, 'name': '服装', 'is_leaf': False}],
            1000003282: [{'id': 1000003285, 'name': '女装', 'is_leaf': False}],
            1000003285: [{'id': CID, 'name': '卫衣', 'is_leaf': True}],
        }
        self.calls = []

    def api(self, method, path, data=None, *, dry_run=False):
        self.calls.append((method, path, data))
        if path != '/shop/getShopCategory':
            raise AssertionError(f'unexpected api {path}')
        return copy.deepcopy(self.tree.get(int(data['cid']), []))


class CategoryFromLiveTest(unittest.TestCase):
    def category(self, schema=None, rule=None):
        import live_category
        return live_category.category_from_live(CID, schema or tp.SCHEMA, rule or RULE, path=PATH)

    def test_properties_and_spec_dimensions_come_from_live_schema_and_rule(self):
        cat = self.category()
        self.assertEqual(cat['category_id'], CID)
        self.assertEqual(cat['path'], ['服装', '女装', '卫衣'])
        props = {p['name']: p for p in cat['properties']}
        self.assertEqual(props['面料材质']['input'], 'composition')
        self.assertEqual(props['品牌']['input'], 'search')
        self.assertEqual(props['货号']['input'], 'text')
        self.assertEqual(props['风格']['input'], 'multi')
        self.assertEqual(props['风格']['options'], [{'name': '休闲风'}])
        self.assertEqual(props['厚度']['allow_custom'], True)
        self.assertEqual(set(props), {'面料材质', '品牌', '货号', '厚度', '风格', '图案', '里料材质', '版型'})
        dims = {d['name']: d for d in cat['spec']['dimensions']}
        self.assertEqual([v['name'] for v in dims['颜色分类']['values']], ['蓝色', '黑色'])
        self.assertEqual([v['name'] for v in dims['尺码大小']['values']], ['XS', 'S'])
        self.assertEqual(dims['颜色分类']['allow_custom'], True)
        self.assertEqual(dims['尺码大小']['allow_custom'], False)

    def test_job_built_from_live_category_and_size_template_from_rule(self):
        job = fill_plan.build_job(tp.style(), self.category())
        self.assertEqual(job['spec_dims'], {'color': '颜色分类', 'size': '尺码大小'})
        self.assertEqual(job['colors'], ['蓝色'])
        self.assertEqual(job['gaps'], [])
        tpl = api_payload.build_size_template(job, self.category(), RULE, 'wt1')
        front = json.loads(tpl['component_front_data'])
        self.assertEqual(front['selectedSpecs'], ['身高(cm)', '体重(斤)'])
        self.assertEqual(front['specOptions'], ['身高(cm)', '体重(斤)', '衣长(cm)'])

    def test_custom_combo_color_follows_live_support_diy(self):
        st = tp.style()
        st['skus'] = [{'merchant_code': 'wt201', 'spec': {'颜色': '黑色/杏色', '尺码': 'XS'}}]
        job = fill_plan.build_job(st, self.category())
        self.assertEqual(job['custom_colors'], ['黑色/杏色'])
        rule = copy.deepcopy(RULE)
        rule['product_spec_rule']['required_spec_details'][0]['support_diy'] = False
        job = fill_plan.build_job(st, self.category(rule=rule))
        self.assertEqual(job['custom_colors'], [])
        self.assertTrue(any(g['field'] == '颜色:黑色/杏色' for g in job['gaps']))

    def test_bad_live_schema_or_rule_raises_value_error(self):
        import live_category
        with self.assertRaises(ValueError):
            live_category.category_from_live(CID, {'data': None}, RULE)
        with self.assertRaises(ValueError):
            live_category.category_from_live(CID, tp.SCHEMA, {'product_spec_rule': {}})

    def test_diy_flag_type_variants_parsed_consistently(self):
        truthy = (True, 1, '1', 'true', 'True', 'TRUE', 'yes', 'on')
        falsy = (False, 0, '0', 'false', 'False', 'no', 'off', '', None, 2)
        import live_category
        for value in truthy:
            schema = copy.deepcopy(tp.SCHEMA)
            schema['data'][3]['diy_type'] = value  # 厚度
            rule = copy.deepcopy(RULE)
            rule['product_spec_rule']['required_spec_details'][0]['support_diy'] = value
            cat = live_category.category_from_live(CID, schema, rule)
            props = {p['name']: p for p in cat['properties']}
            dims = {d['name']: d for d in cat['spec']['dimensions']}
            self.assertTrue(props['厚度']['allow_custom'], value)
            self.assertTrue(dims['颜色分类']['allow_custom'], value)
        for value in falsy:
            schema = copy.deepcopy(tp.SCHEMA)
            schema['data'][3]['diy_type'] = value
            rule = copy.deepcopy(RULE)
            rule['product_spec_rule']['required_spec_details'][0]['support_diy'] = value
            cat = live_category.category_from_live(CID, schema, rule)
            props = {p['name']: p for p in cat['properties']}
            dims = {d['name']: d for d in cat['spec']['dimensions']}
            self.assertFalse(props['厚度']['allow_custom'], value)
            self.assertFalse(dims['颜色分类']['allow_custom'], value)

    def test_find_cids_by_path_walks_live_tree(self):
        import live_category
        cli = FakeTreeCli()
        self.assertEqual(live_category.find_cids_by_path(cli, PATH), {CID})
        self.assertEqual([call[2]['cid'] for call in cli.calls], [0, 1000003282, 1000003285])

    def test_find_cids_by_path_missing_returns_empty(self):
        import live_category
        cli = FakeTreeCli()
        self.assertEqual(live_category.find_cids_by_path(cli, '服装 > 女装 > 不存在'), set())


if __name__ == '__main__':
    unittest.main()
