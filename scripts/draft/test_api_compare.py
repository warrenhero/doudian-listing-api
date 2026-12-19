#!/usr/bin/env python3
"""Compare an addV2 payload with /product/detail readback (show_draft=true)."""
import copy
import json
import unittest

import api_compare


def make_payload():
    pf = {
        '785': [{'value': 0, 'name': '棉44.6%', 'diy_type': 1, 'measure_info': {
            'template_id': 873, 'values': [
                {'module_id': 1854, 'value': '棉', 'unit_id': 0, 'unit_name': ''},
                {'module_id': 1855, 'value': '44.6', 'unit_id': 15, 'unit_name': '%'}]}}],
        '3171': [{'value': 0, 'name': 'wt1', 'diy_type': 0}],
        '241': [{'value': 17314, 'name': '常规款', 'diy_type': 0}],
        '784': [{'value': 11, 'name': '棉', 'diy_type': 0}, {'value': 12, 'name': '氨纶', 'diy_type': 0}],
    }
    prices = [
        {'spec_detail_name1': '蓝色', 'spec_detail_name2': 'XS', 'spec_detail_name3': '', 'code': 'wt101',
         'price': 9999900, 'stock_num': 0, 'step_stock_num': 0, 'supplier_id': '', 'outer_sku_id': '',
         'sell_properties': [
             {'property_id': 2752, 'property_name': '颜色分类', 'value_id': 25121, 'value_name': '蓝色', 'remark': ''},
             {'property_id': 4704, 'property_name': '尺码大小', 'value_id': 21011, 'value_name': 'XS',
              'remark': '80-95斤 卡码往小拍'}]},
        {'spec_detail_name1': '蓝色', 'spec_detail_name2': 'S', 'spec_detail_name3': '', 'code': 'wt102',
         'price': 9999900, 'stock_num': 0, 'step_stock_num': 0, 'supplier_id': '', 'outer_sku_id': '',
         'sell_properties': [
             {'property_id': 2752, 'property_name': '颜色分类', 'value_id': 25121, 'value_name': '蓝色', 'remark': ''},
             {'property_id': 4704, 'property_name': '尺码大小', 'value_id': 9453, 'value_name': 'S',
              'remark': '95-105斤 卡码往小拍'}]},
    ]
    return {
        'product_type': 0, 'category_leaf_id': 1000003351, 'name': '曲阳 ANGE SUNNY【测试连帽卫衣】',
        'pic': 'https://p3-aio.ecombdimg.com/obj/ecom-shop-material/jpeg_m_main1_sx_1_www100-100|'
               'https://p3-aio.ecombdimg.com/obj/ecom-shop-material/jpeg_m_main2_sx_2_www100-100',
        'main_image_three_to_four': 'https://p3-aio.ecombdimg.com/obj/ecom-shop-material/jpeg_m_t1_sx_3_www100-133',
        'white_back_ground_pic_url': 'https://p3-aio.ecombdimg.com/obj/ecom-shop-material/png_m_w1_sx_4_www100-100',
        'description': 'https://p3-aio.ecombdimg.com/obj/ecom-shop-material/jpeg_m_d1_sx_5_www800-800|'
                       'https://p3-aio.ecombdimg.com/obj/ecom-shop-material/jpeg_m_d2_sx_6_www800-800',
        'spec_pic': 'https://p3-aio.ecombdimg.com/obj/ecom-shop-material/jpeg_m_sblue_sx_7_www100-100',
        'reduce_type': 2, 'freight_id': 0, 'mobile': '', 'commit': False, 'start_sale_type': 1,
        'presell_type': 0, 'standard_brand_id': 1054236641, 'outer_product_id': 'wt1',
        'size_info_template_id': 7720105927739654426, 'delivery_delay_day': 2,
        'after_sale_service': {'supply_7day_return': '1', 'supply_day_return_code': '1',
                               'supply_day_return_copywriting': '7天无理由退货', 'supply_day_return_days': '7',
                               'supply_day_return_selector': '7-1'},
        'product_format_new': json.dumps(pf, ensure_ascii=False),
        'specs': '颜色分类|蓝色^尺码大小|XS,S',
        'spec_prices': json.dumps(prices, ensure_ascii=False),
    }


def readback(payload):
    pf = json.loads(payload['product_format_new'])
    actual_pf = {}
    for pid, entries in pf.items():
        actual_pf[pid] = [{'Value': e['value'], 'Name': e['name'], 'PropertyId': int(pid), 'PropertyName': 'x',
                           'diy_type': e['diy_type'], 'measure_info': e.get('measure_info')} for e in entries]
    actual_pf['9999'] = [{'Value': 1, 'Name': '平台默认项', 'PropertyId': 9999, 'PropertyName': '默认',
                          'diy_type': 0, 'measure_info': None}]
    prices = json.loads(payload['spec_prices'])
    dim_names = [d.split('|')[0] for d in payload['specs'].split('^')]
    dim_values = [d.split('|')[1].split(',') for d in payload['specs'].split('^')]
    value_ids = {}
    for dim in dim_names:
        value_ids[dim] = {p['value_name']: p['value_id'] for s in prices for p in s['sell_properties']
                          if p['property_name'] == dim}
    specs = []
    id_by_color = {}
    for idx, (name, values) in enumerate(zip(dim_names, dim_values)):
        vals = []
        for v in values:
            vid = str(value_ids[name].get(v, 0))
            vals.append({'value_id': vid, 'name': v})
            if idx == 0:
                id_by_color[v] = int(vid) if vid.isdigit() else 0
        specs.append({'property_id': 2752 if idx == 0 else 4704, 'name': name, 'values': vals})
    actual_prices = []
    for s in prices:
        actual_prices.append({
            'code': s['code'], 'price': s['price'], 'stock_num': s['stock_num'], 'step_stock_num': 0,
            'supplier_id': '', 'outer_sku_id': '',
            'sell_properties': [
                {'perperty_id': p['property_id'], 'property_name': p['property_name'], 'value_id': p['value_id'],
                 'value_name': p['value_name'], 'remark': p['remark'],
                 'value_spec_detail_id': id_by_color.get(p['value_name'], 0) if p['property_name'] == dim_names[0] else 0}
                for p in s['sell_properties']],
        })
    spec_pics = []
    colors = dim_values[0]
    for color, url in zip(colors, payload['spec_pic'].split(',')):
        spec_pics.append({'spec_detail_id': id_by_color[color], 'pic': api_compare.normalize_url(url)})
    imgs = ''.join(f'<img src="{u}" style="max-width:100%;"/>' for u in payload['description'].split('|'))
    return {
        'product_id': 3860049392476226009, 'status': 0, 'check_status': 1, 'draft_status': 1,
        'name': payload['name'], 'category_detail': {'third_cid': payload['category_leaf_id']},
        'standard_brand_id': payload['standard_brand_id'], 'freight_id': payload['freight_id'],
        'delivery_delay_day': payload['delivery_delay_day'], 'reduce_type': payload['reduce_type'],
        'start_sale_type': payload['start_sale_type'], 'presell_type': payload['presell_type'],
        'mobile': payload['mobile'], 'outer_product_id': payload.get('outer_product_id', ''),
        'size_info_template_id': payload.get('size_info_template_id'),
        'pic': payload['pic'].split('|'),
        'main_image_three_to_four': '[' + ' '.join(payload['main_image_three_to_four'].split('|')) + ']',
        'main_pic_3_4': payload['main_image_three_to_four'].split('|'),
        'white_back_ground_pic_url': payload['white_back_ground_pic_url'],
        'description': f'<p>{imgs}</p>',
        'spec_pics': spec_pics, 'specs': specs, 'spec_prices': actual_prices,
        'product_format_new': json.dumps(actual_pf, ensure_ascii=False),
        'after_sale_service': json.dumps(payload['after_sale_service'], ensure_ascii=False),
    }


class CompareTest(unittest.TestCase):
    def test_match_roundtrip(self):
        p = make_payload()
        self.assertEqual(api_compare.compare(p, readback(p), cleared=[1869, 3059]), [])

    def test_diffs_detected(self):
        p = make_payload()
        d = readback(p)
        d['name'] = '别的标题'
        d['draft_status'] = 2
        d['spec_prices'][0]['price'] = 100
        d['spec_prices'][1]['sell_properties'][1]['remark'] = ''
        d['description'] = '<p><img src="https://x/ecom-shop-material/jpeg_m_d2_sx_6_www800-800"/></p>'
        d['spec_pics'][0]['pic'] = 'ecom-shop-material/jpeg_m_other'
        d['after_sale_service'] = json.dumps({'supply_7day_return': '1'})
        d['delivery_delay_day'] = 1
        d['pic'] = d['pic'][:1]
        d['specs'][1]['values'] = d['specs'][1]['values'][:1]
        d['spec_prices'] = d['spec_prices'] + [dict(d['spec_prices'][1], code='wt999')]
        pf = json.loads(d['product_format_new'])
        pf['785'][0]['measure_info']['values'][1]['value'] = '50'
        pf['1869'] = [{'Value': 1, 'Name': '卡通人物', 'PropertyId': 1869, 'PropertyName': '图案',
                       'diy_type': 0, 'measure_info': None}]
        del pf['241']
        d['product_format_new'] = json.dumps(pf, ensure_ascii=False)
        diffs = api_compare.compare(p, d, cleared=[1869])
        fields = {x['field'] for x in diffs}
        for expect in ('name', 'draft_status', 'spec_prices:wt101:price', 'spec_prices:wt102:sell_properties',
                       'description', 'spec_pic', 'after_sale_service', 'delivery_delay_day', 'pic',
                       'specs', 'spec_prices:count', 'product_format_new:785', 'product_format_new:241',
                       'product_format_new:1869(clear)'):
            self.assertIn(expect, fields, expect)

    def test_spec_prices_accepts_json_string(self):
        p = make_payload()
        d = readback(p)
        d['spec_prices'] = json.dumps(d['spec_prices'], ensure_ascii=False)
        d['product_format_new'] = json.loads(d['product_format_new'])  # already a dict
        d['after_sale_service'] = p['after_sale_service']  # already a dict
        self.assertEqual(api_compare.compare(p, d), [])

    def test_optional_fields_skipped_and_mobile_masked(self):
        p = make_payload()
        p['mobile'] = '13800001111'
        p['outer_product_id'] = ''
        p.pop('size_info_template_id')
        p.pop('main_image_three_to_four')
        p.pop('white_back_ground_pic_url')
        p.pop('presell_type')
        d = readback(make_payload())
        d['mobile'] = '138******11'
        d['out_product_id'] = 'whatever'
        del d['size_info_template_id']
        d['main_image_three_to_four'] = '[]'
        d['main_pic_3_4'] = []
        d['white_back_ground_pic_url'] = 'https://x/ecom-shop-material/other'
        del d['presell_type']
        self.assertEqual(api_compare.compare(p, d), [])
        d['mobile'] = '13800001111'
        self.assertEqual(api_compare.compare(p, d), [])
        d['mobile'] = '138******11'
        self.assertEqual(api_compare.compare(p, d), [])
        d['mobile'] = '166******81'
        self.assertIn('mobile', {x['field'] for x in api_compare.compare(p, d)})
        d['mobile'] = '16600001111'
        self.assertIn('mobile', {x['field'] for x in api_compare.compare(p, d)})

    def test_multi_three_to_four_live_format_and_legacy_formats(self):
        p = make_payload()
        urls = ['https://p3-aio.ecombdimg.com/obj/ecom-shop-material/jpeg_m_t1_sx_3_www100-133',
                'https://p3-aio.ecombdimg.com/obj/ecom-shop-material/jpeg_m_t2_sx_8_www100-133',
                'https://p3-aio.ecombdimg.com/obj/ecom-shop-material/jpeg_m_t3_sx_9_www100-133']
        p['main_image_three_to_four'] = '|'.join(urls)
        d = readback(p)
        self.assertEqual(d['main_image_three_to_four'], '[' + ' '.join(urls) + ']')
        self.assertEqual(api_compare.compare(p, d), [])
        for raw in (json.dumps(urls), '|'.join(urls), ' '.join(urls), '[' + ' '.join(urls) + ']'):
            d2 = copy.deepcopy(d)
            d2['main_pic_3_4'] = []
            d2['main_image_three_to_four'] = raw
            self.assertEqual(api_compare.compare(p, d2), [], raw)
        d3 = copy.deepcopy(d)
        d3['main_pic_3_4'] = []
        d3['main_image_three_to_four'] = '[https://x/ecom-shop-material/jpeg_m_other1 https://x/ecom-shop-material/jpeg_m_other2]'
        self.assertIn('main_image_three_to_four', {x['field'] for x in api_compare.compare(p, d3)})

    def test_empty_sku_code_matches_by_spec_names(self):
        p = make_payload()
        prices = json.loads(p['spec_prices'])
        for sku in prices:
            sku['code'] = ''
        p['spec_prices'] = json.dumps(prices, ensure_ascii=False)
        d = readback(p)
        self.assertEqual(api_compare.compare(p, d), [])

    def test_specs_with_only_value_id_matches(self):
        p = make_payload()
        d = readback(p)
        self.assertTrue(all('id' not in v for dim in d['specs'] for v in dim['values']))
        self.assertTrue(all('value_id' in v for dim in d['specs'] for v in dim['values']))
        self.assertEqual(api_compare.compare(p, d), [])

    def test_specs_and_spec_pics_with_only_id_match(self):
        p = make_payload()
        d = readback(p)
        for dim in d['specs']:
            for v in dim['values']:
                v['id'] = v.pop('value_id')
        # spec_pics spec_detail_id 与 id 口径一致，名称仍比对
        self.assertEqual(api_compare.compare(p, d), [])
        d['specs'][0]['values'][0]['name'] = '错误颜色'
        fields = {x['field'] for x in api_compare.compare(p, d)}
        self.assertIn('specs', fields)

    def test_spec_id_mismatch_between_specs_and_spec_pics_detected(self):
        p = make_payload()
        d = readback(p)
        d['specs'][0]['values'][0]['value_id'] = '999999'
        d['spec_pics'][0]['spec_detail_id'] = 999999
        d['specs'][0]['values'][0]['name'] = '蓝色'
        fields = {x['field'] for x in api_compare.compare(p, d)}
        self.assertIn('specs', fields)

    def test_duplicate_sku_key_reported(self):
        p = make_payload()
        prices = json.loads(p['spec_prices'])
        prices[1]['code'] = 'wt101'
        p['spec_prices'] = json.dumps(prices, ensure_ascii=False)
        d = readback(p)
        fields = {x['field'] for x in api_compare.compare(p, d)}
        self.assertIn('spec_prices:wt101:duplicate', fields)

    def test_custom_color_zero_value_id_accepted(self):
        p = make_payload()
        p['specs'] = '颜色分类|黑色/杏色^尺码大小|XS,S'
        prices = json.loads(p['spec_prices'])
        for s in prices:
            s['spec_detail_name1'] = '黑色/杏色'
            s['sell_properties'][0].update(value_id=0, value_name='黑色/杏色')
        p['spec_prices'] = json.dumps(prices, ensure_ascii=False)
        d = readback(p)
        d['specs'][0]['values'][0]['value_id'] = '0'
        d['spec_prices'][0]['sell_properties'][0]['value_id'] = 0
        d['spec_prices'][1]['sell_properties'][0]['value_id'] = 0
        self.assertEqual(api_compare.compare(p, d), [])

    def test_normalize_url(self):
        self.assertEqual(api_compare.normalize_url('https://p3-aio.ecombdimg.com/obj/ecom-shop-material/a_sx_1'),
                         'ecom-shop-material/a_sx_1')
        self.assertEqual(api_compare.normalize_url('ecom-shop-material/a_sx_1'), 'ecom-shop-material/a_sx_1')
        self.assertEqual(api_compare.normalize_url(''), '')


if __name__ == '__main__':
    unittest.main()
