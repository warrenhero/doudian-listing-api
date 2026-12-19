#!/usr/bin/env python3
"""Synthetic tests for base_input. read_rows is injected; no Lark access."""
import importlib.util, json, unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent


def _load(name):
    spec = importlib.util.spec_from_file_location(name, HERE / (name + '.py'))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


bi = _load('base_input')
g = _load('draft_guard')
TABLES = {'batches': 'tB', 'products': 'tP', 'fields': 'tF', 'sku_images': 'tS'}


def frow(rid, key, value, source='ERP', status='已填', product='p1'):
    # single-select cells arrive as arrays, as lark-cli returns them
    return {'record_id': rid, '款': [{'id': product}], '字段键': key, '字段名': key, '值': value,
            '来源': [source], '状态': [status], '必填': False, '证据': 'e'}


def make_reader(products, fields, skus, shop='虚构测试店'):
    def read_rows(base, table, flt=None):
        if table == 'tB':
            return [{'record_id': 'b1', '批次号': 'B1', '目标店铺': shop}]
        return {'tP': products, 'tF': fields, 'tS': skus}[table]
    return read_rows


def product(rid='p1', data='已确认', draft='未开始', key='S1'):
    return {'record_id': rid, '款式键': key, '商品名称': '测试款', '类目': '虚构类目>测试叶子',
            '资料状态': [data], '草稿状态': [draft] if draft else None}


class Tests(unittest.TestCase):
    def test_unconfirmed_product_excluded_and_raises(self):
        rd = make_reader([product(data='待确认')], [], [])
        with self.assertRaises(bi.NotConfirmed) as cm:
            bi.load_confirmed('tok', TABLES, 'B1', read_rows=rd)
        self.assertIn('S1', str(cm.exception))

    def test_already_saved_product_excluded(self):
        for st in ('草稿已保存', '填充中', '未知'):
            rd = make_reader([product(draft=st), product('p2', key='S2')], [], [])
            out = bi.load_confirmed('tok', TABLES, 'B1', read_rows=rd)
            self.assertEqual([x['style_key'] for x in out], ['S2'], st)

    def test_rerun_allows_saved_and_carries_draft_id(self):
        p = dict(product(draft='草稿已保存'), 草稿ID='D1')
        out = bi.load_confirmed('tok', TABLES, 'B1', read_rows=make_reader([p], [], []), allow_rerun=True)
        self.assertEqual(out[0]['draft_id'], 'D1')

    def test_rerun_still_blocks_filling_and_unknown(self):
        for st in ('填充中', '未知'):
            rd = make_reader([product(draft=st)], [], [])
            with self.assertRaises(bi.NotConfirmed, msg=st):
                bi.load_confirmed('tok', TABLES, 'B1', read_rows=rd, allow_rerun=True)

    def test_carries_title_and_draft_state(self):
        p = dict(product(draft='阻塞'), 标题='曲阳 ANGE SUNNY【测试款】')
        out = bi.load_confirmed('tok', TABLES, 'B1', read_rows=make_reader([p], [], []))
        self.assertEqual(out[0]['title'], '曲阳 ANGE SUNNY【测试款】')
        self.assertEqual(out[0]['draft_state'], '阻塞')

    def test_gap_rows_not_in_facts(self):
        rows = [frow('r1', 'a', '1'), frow('r2', 'b', None, status='缺失'), frow('r3', 'c', 'x', status='待确认')]
        self.assertEqual(set(bi.facts_from_rows(rows)), {'a'})
        rows = [dict(frow('r1', 'a', '1'), 状态='已填')]  # string status also accepted
        self.assertEqual(set(bi.facts_from_rows(rows)), {'a'})

    def test_vision_origin_is_customer_confirmed(self):
        f = bi.facts_from_rows([frow('r1', 'neck', '圆领', source='看图')])['neck']
        self.assertEqual((f['origin'], f['nature'], f['value']), ('customer_confirmed', 'real', '圆领'))
        self.assertTrue(f['source_ref'].endswith('r1'))

    def test_erp_origin_is_customer(self):
        for s in ('ERP', '水洗标OCR', '人工', '默认值'):
            f = bi.facts_from_rows([frow('r1', 'k', 'v', source=s)])['k']
            self.assertEqual(f['origin'], 'customer', s)

    def test_material_text_becomes_parts(self):
        f = bi.facts_from_rows([frow('r1', '面料材质', '44.6%棉 55.4%低弹丝')])['面料材质']
        self.assertEqual(f['value'], {'面料': [{'name': '棉', 'percent': 44.6}, {'name': '低弹丝', 'percent': 55.4}]})

    def test_material_name_with_space_survives(self):
        v = bi.normalize_value('面料材质', '60%再生 纤维素纤维 40%涤纶')
        self.assertEqual([p['name'] for p in v['面料']], ['再生 纤维素纤维', '涤纶'])

    def test_material_not_100_is_dropped(self):
        for bad in ('44.6%棉 55%低弹丝', '棉100%', '50%棉 50%', '%棉', '50%棉 50%棉'):
            self.assertEqual(bi.facts_from_rows([frow('r1', '面料材质', bad)]), {}, bad)

    def test_lining_content_validated_text_kept(self):
        f = bi.facts_from_rows([frow('r1', '里料材质成分含量', '棉65% 涤纶35%')])
        self.assertEqual(f['里料材质成分含量']['value'], '棉65% 涤纶35%')
        self.assertEqual(bi.facts_from_rows([frow('r1', '里料材质成分含量', '棉65% 涤纶30%')]), {})

    def test_json_text_parsed_or_dropped(self):
        self.assertEqual(bi.facts_from_rows([frow('r1', '里料材质', '["棉","涤纶"]')])['里料材质']['value'], ['棉', '涤纶'])
        self.assertEqual(bi.facts_from_rows([frow('r1', '里料材质', '["棉",')]), {})
        self.assertEqual(bi.facts_from_rows([frow('r1', '体重区间', '{bad')]), {})

    def test_height_object_becomes_range_with_unit(self):
        f = bi.facts_from_rows([frow('r1', '身高', '{"最小": 155, "最大": 175}')])['身高']
        self.assertEqual((f['value'], f['unit']), ([155, 175], 'cm'))

    def test_weight_object_kept_as_dict(self):
        v = '{"XS": {"最小": 80, "最大": 95}}'
        self.assertEqual(bi.facts_from_rows([frow('r1', '体重区间', v)])['体重区间']['value'], {'XS': {'最小': 80, '最大': 95}})

    def test_empty_source_filled_row_is_manual(self):
        r = frow('r1', 'k', 'v')
        r['来源'] = None
        f = bi.facts_from_rows([r])['k']
        self.assertEqual(f['origin'], 'customer')
        r['来源'] = []
        self.assertIn('k', bi.facts_from_rows([r]))
        r['来源'], r['状态'] = None, ['待确认']
        self.assertEqual(bi.facts_from_rows([r]), {})

    def test_pending_row_with_empty_source_list_is_skipped_not_a_crash(self):
        r = frow('r1', 'k', None, status='待确认')
        r['来源'] = []  # lark-cli returns an empty array for a cleared single-select
        self.assertEqual(bi.facts_from_rows([r, frow('r2', 'k2', 'v')]).keys(), {'k2'})

    def test_unknown_source_still_dropped(self):
        self.assertEqual(bi.facts_from_rows([frow('r1', 'k', 'v', source='乱写')]), {})

    def test_sku_without_code_reported(self):
        skus = [{'record_id': 's1', '关联商品': [{'id': 'p1'}], '商品编码': '', '颜色': '黑', '尺码': 'S'}]
        out = bi.load_confirmed('tok', TABLES, 'B1', read_rows=make_reader([product()], [], skus))[0]
        self.assertEqual(out['skus'], [])
        self.assertTrue(any('s1' in w for w in out['skipped_skus']))

    def test_a_output_flows_through_guard_plan(self):
        rows = [frow('r1', '面料材质', '44.6%棉 55.4%低弹丝'), frow('r2', '里料材质', '["棉","涤纶"]'),
                frow('r3', '里料材质成分含量', '棉65% 涤纶35%'), frow('r4', '身高', '{"最小": 155, "最大": 175}', source='默认值')]
        out = bi.load_confirmed('tok', TABLES, 'B1', read_rows=make_reader([product()], rows, []))[0]
        shop, cat = out['shop'], out['category']
        pkt = {'mode': 'draft_only', 'publish': False, 'save_authorized': True, 'shop': shop,
               'style_key': out['style_key'], 'category': cat, 'source_hash': 'synthetic',
               'page': {'shop': shop, 'category': cat, 'eligibility': 'confirmed', 'blocked': False,
                        'new_or_authorized_draft': True, 'fields_complete': True,
                        'fields': [{'key': '面料材质', 'type': 'material', 'material_options_verified': True},
                                   {'key': '里料材质', 'type': 'multi_enum', 'context_hash': 'c', 'options_complete': True,
                                    'options': [{'label': '棉', 'id': 'a'}, {'label': '涤纶', 'id': 'b'}]},
                                   {'key': '里料材质成分含量', 'type': 'text'},
                                   {'key': '身高', 'type': 'range', 'unit': 'cm', 'minimum': 0}]},
               'facts': out['facts'], 'skus': []}
        res = g.plan(pkt)
        self.assertEqual({a['field'] for a in res['allowed_fields']}, {'面料材质', '里料材质', '里料材质成分含量', '身高'})

    def test_merchant_code_leading_zero_kept(self):
        sku = {'record_id': 's1', '关联商品': [{'id': 'p1'}], '商品编码': '00123', '颜色': '黑', '尺码': 'S'}
        out = bi.load_confirmed('tok', TABLES, 'B1', read_rows=make_reader([product()], [], [sku]))
        self.assertEqual(out[0]['skus'][0]['merchant_code'], '00123')
        self.assertEqual(out[0]['skus'][0]['spec'], {'颜色': '黑', '尺码': 'S'})
        self.assertEqual(out[0]['shop'], '虚构测试店')

    def test_invalid_fact_values_record_reasons_for_upper_layer(self):
        issues = []
        rows = [frow('r1', '面料材质', '50%棉 50%'), frow('r2', '体重区间', '{bad')]
        self.assertEqual(bi.facts_from_rows(rows, issues=issues), {})
        self.assertEqual(len(issues), 2)
        self.assertIn('面料材质', str(issues))
        self.assertIn('体重区间', str(issues))
        self.assertIn('r1', str(issues))
        out = bi.load_confirmed('tok', TABLES, 'B1', read_rows=make_reader([product()], rows, []))[0]
        self.assertEqual(out['skipped_facts'], issues)

    def test_empty_or_missing_links_are_fail_closed(self):
        self.assertFalse(bi._linked({'款': []}, '款', 'p1'))
        self.assertFalse(bi._linked({'款': None}, '款', 'p1'))
        self.assertFalse(bi._linked({}, '款', 'p1'))
        self.assertFalse(bi._linked({'款': ''}, '款', 'p1'))
        self.assertTrue(bi._linked({'款': [{'id': 'p1'}]}, '款', 'p1'))
        rows = [frow('r1', 'a', '1'), dict(frow('r2', 'b', '2'), 款=[])]
        out = bi.load_confirmed('tok', TABLES, 'B1', read_rows=make_reader([product()], rows, []))[0]
        self.assertEqual(set(out['facts']), {'a'})
        skus = [{'record_id': 's1', '关联商品': [], '商品编码': '001', '颜色': '黑', '尺码': 'S'}]
        out2 = bi.load_confirmed('tok', TABLES, 'B1', read_rows=make_reader([product()], [], skus))[0]
        self.assertEqual(out2['skus'], [])
        self.assertEqual(out2['skipped_skus'], [])

    def test_duplicate_style_keys_in_batch_rejected(self):
        products = [product('p1', key='S1'), product('p2', key='S1')]
        with self.assertRaises(bi.NotConfirmed) as cm:
            bi.load_confirmed('tok', TABLES, 'B1', read_rows=make_reader(products, [], []))
        self.assertIn('S1', str(cm.exception))

    def test_facts_accepted_by_draft_guard_plan(self):
        rows = [frow('r1', 'neck', '圆领'), frow('r2', 'note', '文本', source='人工'), frow('r3', 'gap', None, status='缺失')]
        out = bi.load_confirmed('tok', TABLES, 'B1', read_rows=make_reader([product()], rows, []))[0]
        shop, cat = out['shop'], out['category']
        pkt = {'mode': 'draft_only', 'publish': False, 'save_authorized': True, 'shop': shop,
               'style_key': out['style_key'], 'category': cat, 'source_hash': 'synthetic',
               'page': {'shop': shop, 'category': cat, 'eligibility': 'confirmed', 'blocked': False,
                        'new_or_authorized_draft': True, 'fields_complete': True,
                        'fields': [{'key': 'neck', 'label': '领型', 'type': 'enum', 'context_hash': 'ctx',
                                    'options_complete': True, 'options': [{'label': '圆领', 'id': 'o1'}]},
                                   {'key': 'note', 'type': 'text'}]},
               'facts': out['facts'], 'skus': []}
        res = g.plan(pkt)
        self.assertFalse(res.get('hard_blocks'))
        self.assertEqual({a['field'] for a in res['allowed_fields']}, {'neck', 'note'})


class ContractSourceTest(unittest.TestCase):
    def test_contract_uses_authoritative_config_and_matches_reference_copy(self):
        root = HERE.parents[1]
        primary = root / 'resources' / 'config' / 'base-contract.json'
        reference = root / 'references' / 'draft' / 'base-contract.json'
        primary_data = json.loads(primary.read_text(encoding='utf-8'))
        reference_data = json.loads(reference.read_text(encoding='utf-8'))
        self.assertEqual(reference_data, primary_data)
        self.assertEqual(Path(bi.CONTRACT_PATH).resolve(), primary.resolve())
        self.assertEqual(bi.CONTRACT, primary_data)


if __name__ == '__main__':
    unittest.main()
