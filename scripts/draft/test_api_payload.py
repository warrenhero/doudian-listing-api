#!/usr/bin/env python3
"""Build addV2 payloads from job v2 + live category schema/rule + material URLs. Offline pure functions."""
import json
import unittest
from decimal import Decimal

import api_payload
import fill_plan

CATEGORY = {'category_id': 1000003351, 'properties': [
    {'name': '面料材质', 'input': 'composition', 'allow_custom': True},
    {'name': '品牌', 'input': 'search', 'options': [{'name': '无品牌'}]},
    {'name': '货号', 'input': 'text'},
    {'name': '厚度', 'input': 'single', 'allow_custom': True, 'options': [{'name': '常规款'}]},
    {'name': '风格', 'input': 'multi', 'options': [{'name': '休闲风'}]},
    {'name': '图案', 'input': 'multi', 'options': [{'name': '卡通人物'}]},
    {'name': '里料材质', 'input': 'multi', 'options': [{'name': '棉'}, {'name': '聚氨酯弹性纤维（氨纶）'}]},
    {'name': '版型', 'input': 'single', 'options': [{'name': '宽松型'}]},
], 'spec': {'dimensions': [
    {'name': '颜色分类', 'allow_custom': True, 'values': [{'name': '蓝色'}, {'name': '黑色'}]},
    {'name': '尺码大小', 'values': [{'name': 'XS'}, {'name': 'S'}]}],
    'limits': {'disable_add': False}},
    'size_table': {'basic_dimensions': ['身高(cm)', '体重(斤)'], 'useful_dimensions': ['身高(cm)', '体重(斤)', '衣长(cm)']}}

SCHEMA = {'tpl_type': 2, 'data': [
    {'property_id': 785, 'property_name': '面料材质', 'type': 'multi_value_measure', 'diy_type': 1, 'options': [],
     'measure_templates': [{'template_id': 873, 'value_modules': [
         {'module_id': 1854, 'input_type': 'enum_diy', 'values': [{'value_name': '棉'}, {'value_name': '低弹丝'}],
          'units': [], 'prefix': '', 'suffix': ''},
         {'module_id': 1855, 'input_type': 'input', 'values': [],
          'units': [{'unit_id': 15, 'unit_name': '%'}], 'prefix': '', 'suffix': ''}]}]},
    {'property_id': 1687, 'property_name': '品牌', 'type': 'select', 'options': [], 'diy_type': 0},
    {'property_id': 3171, 'property_name': '货号', 'type': 'text', 'options': [], 'diy_type': 0},
    {'property_id': 241, 'property_name': '厚度', 'type': 'select', 'options': [{'value_id': 17314, 'value': '17314', 'name': '常规款'}], 'diy_type': 1},
    {'property_id': 2592, 'property_name': '风格', 'type': 'multi_select', 'options': [{'value_id': 196248, 'name': '休闲风'}], 'diy_type': 1},
    {'property_id': 1869, 'property_name': '图案', 'type': 'multi_select', 'options': [{'value_id': 1, 'name': '卡通人物'}], 'diy_type': 1},
    {'property_id': 784, 'property_name': '里料材质', 'type': 'multi_select',
     'options': [{'value_id': 11, 'name': '棉'}, {'value_id': 12, 'name': '聚氨酯弹性纤维（氨纶）'}], 'diy_type': 0},
    {'property_id': 3059, 'property_name': '版型', 'type': 'select', 'options': [{'value_id': 21, 'name': '宽松型'}], 'diy_type': 1},
]}

RULE = {
    'product_spec_rule': {'required_spec_details': [
        {'sell_property_id': 2752, 'sell_property_name': '颜色分类', 'support_diy': True, 'support_remark': True,
         'property_values': [{'sell_property_value_id': 25121, 'sell_property_value_name': '蓝色'},
                             {'sell_property_value_id': 25122, 'sell_property_value_name': '黑色'}]},
        {'sell_property_id': 4704, 'sell_property_name': '尺码大小', 'support_diy': False, 'support_remark': True,
         'property_values': [{'sell_property_value_id': 21011, 'sell_property_value_name': 'XS'},
                             {'sell_property_value_id': 9453, 'sell_property_value_name': 'S'}]}]},
    'after_sale_rule': {'supply_day_return_rule': {'enable': True, 'options': [{'name': '7天无理由退货', 'value': '7-1'}]}},
    'fulfillment_rule': {'normal_rule': {'delay_options': [9999, 1, 2]}},
    'component_template_rule': {
        'support_template_sub_type': 'clothing',
        'size_dimensions': {
            'useful_dimensions': ['身高(cm)', '体重(斤)', '衣长(cm)', '胸围(cm)', '肩宽(cm)', '袖长(cm)'],
            'other_dimensions': ['后衣长(cm)', '袖肥(cm)'],
        },
    },
}

IMAGES = {'main': ['https://img/m1'], 'main_3_4': ['https://img/t1'], 'white_bg': ['https://img/w1'],
          'detail': ['https://img/d1', 'https://img/d2'], 'spec_by_color': {'蓝色': 'https://img/s-blue'}}

OPTIONS = {'title': '曲阳 ANGE SUNNY【测试连帽卫衣】', 'style_key': 'wt1', 'category_leaf_id': 1000003351,
           'brand_id': 1054236641, 'freight_id': 0, 'mobile': '40012345', 'outer_product_id': 'wt1',
           'size_info_template_id': '7720105927739654426'}


def fact(value):
    return {'value': value, 'source_ref': 'base:x', 'origin': 'customer', 'nature': 'real'}


def style(**over):
    facts = {'面料材质': fact({'面料': [{'name': '棉', 'percent': 44.6}, {'name': '低弹丝', 'percent': 55.4}]}),
             '品牌': fact('ANGE QUYANG'), '货号': fact('wt1'), '厚度': fact('常规款'), '风格': fact(['休闲风']),
             '里料材质': fact(['棉', '氨纶']), '草稿价': fact('99999'), '初始库存': fact('0'),
             '身高': fact([155, 175]),
             '体重区间': fact({'XS': {'最小': 80, '最大': 95}, 'S': {'最小': 95, '最大': 105}}),
             '首次上新现货发货时间': fact({'小时': 48})}
    facts.update({k: fact(v) for k, v in over.items()})
    return {'style_key': 'wt1', 'facts': facts, 'skus': [
        {'merchant_code': 'wt102', 'spec': {'颜色': '蓝色', '尺码': 'S'}},
        {'merchant_code': 'wt101', 'spec': {'颜色': '蓝色', '尺码': 'XS'}}]}


def make_payload(**kw):
    job = fill_plan.build_job(style(), CATEGORY)
    opts = dict(OPTIONS, **kw.pop('options', {}))
    images = kw.pop('images', IMAGES)
    return api_payload.build_payload(job, SCHEMA, RULE, images, opts)


class BuildPayloadTest(unittest.TestCase):
    def test_basic_payload_fields(self):
        p = make_payload()
        self.assertEqual(p['product_type'], 0)
        self.assertEqual(p['category_leaf_id'], 1000003351)
        self.assertEqual(p['name'], OPTIONS['title'])
        self.assertEqual(p['pic'], 'https://img/m1')
        self.assertEqual(p['main_image_three_to_four'], 'https://img/t1')
        self.assertEqual(p['white_back_ground_pic_url'], 'https://img/w1')
        self.assertEqual(p['description'], 'https://img/d1|https://img/d2')
        self.assertEqual(p['spec_pic'], 'https://img/s-blue')
        self.assertEqual(p['reduce_type'], 2)
        self.assertEqual(p['freight_id'], 0)
        self.assertEqual(p['delivery_delay_day'], 2)
        self.assertIs(p['commit'], False)
        self.assertEqual(p['start_sale_type'], 1)
        self.assertEqual(p['standard_brand_id'], 1054236641)
        self.assertEqual(p['outer_product_id'], 'wt1')
        self.assertEqual(p['size_info_template_id'], 7720105927739654426)
        self.assertEqual(p['after_sale_service'], {
            'supply_7day_return': '1', 'supply_day_return_code': '1', 'supply_day_return_copywriting': '7天无理由退货',
            'supply_day_return_days': '7', 'supply_day_return_selector': '7-1'})

    def test_specs_and_spec_prices(self):
        p = make_payload()
        self.assertEqual(p['specs'], '颜色分类|蓝色^尺码大小|XS,S')
        prices = json.loads(p['spec_prices'])
        self.assertEqual([s['code'] for s in prices], ['wt101', 'wt102'])
        self.assertEqual([s['price'] for s in prices], [9999900, 9999900])
        self.assertEqual([s['stock_num'] for s in prices], [0, 0])
        self.assertEqual(prices[0]['spec_detail_name1'], '蓝色')
        self.assertEqual(prices[0]['spec_detail_name2'], 'XS')
        props = prices[0]['sell_properties']
        self.assertEqual(props[0], {'property_id': 2752, 'property_name': '颜色分类', 'value_id': 25121,
                                    'value_name': '蓝色', 'remark': ''})
        self.assertEqual(props[1], {'property_id': 4704, 'property_name': '尺码大小', 'value_id': 21011,
                                    'value_name': 'XS', 'remark': '80-95斤 卡码往小拍'})
        self.assertEqual(prices[1]['sell_properties'][1]['remark'], '95-105斤 卡码往小拍')

    def test_product_format_new(self):
        p = make_payload()
        pf = json.loads(p['product_format_new'])
        self.assertEqual(len(pf['785']), 2)
        self.assertEqual(pf['785'][0]['name'], '棉44.6%')
        self.assertEqual(pf['785'][0]['diy_type'], 1)
        mv = pf['785'][0]['measure_info']
        self.assertEqual(mv['template_id'], 873)
        self.assertEqual([(v['module_id'], v['value'], v['unit_id']) for v in mv['values']],
                         [(1854, '棉', 0), (1855, '44.6', 15)])
        self.assertEqual(pf['785'][1]['measure_info']['values'][1]['value'], '55.4')
        self.assertNotIn('1687', pf)  # brand goes to standard_brand_id
        self.assertEqual(pf['3171'], [{'value': 0, 'name': 'wt1', 'diy_type': 0}])
        self.assertEqual(pf['241'][0]['value'], 17314)
        self.assertEqual(pf['241'][0]['diy_type'], 0)
        self.assertEqual(pf['2592'][0]['value'], 196248)
        self.assertEqual([e['value'] for e in pf['784']], [11, 12])
        self.assertNotIn('1869', pf)  # clear fields are omitted
        self.assertNotIn('3059', pf)

    def test_custom_color_uses_value_id_zero(self):
        category = json.loads(json.dumps(CATEGORY))
        category['spec']['dimensions'][0]['values'].append({'name': '蓝色'})
        st = style()
        st['skus'] = [{'merchant_code': 'wt201', 'spec': {'颜色': '黑色/杏色', '尺码': 'XS'}}]
        job = fill_plan.build_job(st, category)
        self.assertEqual(job['custom_colors'], ['黑色/杏色'])
        imgs = dict(IMAGES, spec_by_color={'黑色/杏色': 'https://img/s-combo'})
        p = api_payload.build_payload(job, SCHEMA, RULE, imgs, OPTIONS)
        self.assertEqual(p['specs'], '颜色分类|黑色/杏色^尺码大小|XS')
        props = json.loads(p['spec_prices'])[0]['sell_properties']
        self.assertEqual((props[0]['value_id'], props[0]['value_name']), (0, '黑色/杏色'))

    def test_missing_spec_color_raises(self):
        with self.assertRaises(api_payload.PayloadError) as cm:
            make_payload(images={'main': ['m'], 'main_3_4': [], 'white_bg': [], 'detail': ['d'],
                                 'spec_by_color': {}})
        self.assertIn('规格图缺 蓝色', str(cm.exception))

    def test_too_many_images_raises(self):
        imgs = dict(IMAGES, detail=[f'https://img/d{i}' for i in range(50)])
        with self.assertRaises(api_payload.PayloadError):
            make_payload(images=imgs)

    def test_mobile_and_detail_required(self):
        with self.assertRaises(api_payload.PayloadError) as cm:
            make_payload(options={'mobile': ''})
        self.assertIn('mobile', str(cm.exception))
        with self.assertRaises(api_payload.PayloadError) as cm:
            make_payload(images=dict(IMAGES, detail=[]))
        self.assertIn('description', str(cm.exception))

    def test_after_sale_policy_codes(self):
        rule = json.loads(json.dumps(RULE))
        rule['after_sale_rule']['supply_day_return_rule']['options'] = [
            {'name': '7天无理由退货（使用后不支持）', 'value': '7-5'}]
        job = fill_plan.build_job(style(), CATEGORY)
        p = api_payload.build_payload(job, SCHEMA, rule, IMAGES, OPTIONS)
        self.assertEqual(p['after_sale_service'], {
            'supply_7day_return': '2', 'supply_day_return_code': '5',
            'supply_day_return_copywriting': '7天无理由退货（使用后不支持）',
            'supply_day_return_days': '7', 'supply_day_return_selector': '7-5'})
        rule['after_sale_rule']['supply_day_return_rule']['options'] = [{'name': '未知', 'value': '7-9'}]
        with self.assertRaises(api_payload.PayloadError):
            api_payload.build_payload(job, SCHEMA, rule, IMAGES, OPTIONS)

    def test_unknown_size_raises(self):
        st = style()
        st['skus'] = [{'merchant_code': 'wt201', 'spec': {'颜色': '蓝色', '尺码': 'XXXL'}}]
        job = fill_plan.build_job(st, CATEGORY)
        with self.assertRaises(api_payload.PayloadError) as cm:
            api_payload.build_payload(job, SCHEMA, RULE, IMAGES, OPTIONS)
        self.assertIn('XXXL', str(cm.exception))

    def test_delivery_delay_mapping(self):
        for hours, day in ((24, 1), (48, 2), (0, 9999)):
            job =fill_plan.build_job(style(**{'首次上新现货发货时间': {'小时': hours}}), CATEGORY)
            p = api_payload.build_payload(job, SCHEMA, RULE, IMAGES, OPTIONS)
            self.assertEqual(p['delivery_delay_day'], day, hours)
        job = fill_plan.build_job(style(**{'首次上新现货发货时间': {'小时': 72}}), CATEGORY)
        with self.assertRaises(api_payload.PayloadError):
            api_payload.build_payload(job, SCHEMA, RULE, IMAGES, OPTIONS)

    def test_missing_or_empty_shipping_raises_instead_of_defaulting_to_same_day(self):
        st = style()
        del st['facts']['首次上新现货发货时间']
        job = fill_plan.build_job(st, CATEGORY)
        self.assertIsNone(job['shipping'])
        with self.assertRaises(api_payload.PayloadError):
            api_payload.build_payload(job, SCHEMA, RULE, IMAGES, OPTIONS)
        for bad in (None, '', ' '):
            with self.assertRaises(api_payload.PayloadError, msg=repr(bad)):
                api_payload._delivery_delay_day(bad, RULE)
        self.assertEqual(api_payload._delivery_delay_day(0, RULE), 9999)
        self.assertEqual(api_payload._delivery_delay_day('0小时', RULE), 9999)

    def test_bad_price_raises(self):
        job = fill_plan.build_job(style(草稿价='0'), CATEGORY)
        with self.assertRaises(api_payload.PayloadError):
            api_payload.build_payload(job, SCHEMA, RULE, IMAGES, OPTIONS)
        job = fill_plan.build_job(style(草稿价='9.999'), CATEGORY)
        with self.assertRaises(api_payload.PayloadError):
            api_payload.build_payload(job, SCHEMA, RULE, IMAGES, OPTIONS)
        for bad in ('nan', 'NaN', 'inf', 'Infinity', '-Infinity'):
            job = fill_plan.build_job(style(草稿价=bad), CATEGORY)
            with self.assertRaises(api_payload.PayloadError, msg=bad):
                api_payload.build_payload(job, SCHEMA, RULE, IMAGES, OPTIONS)

    def test_extract_template_id_rejects_non_id_values(self):
        for bad in (0, '0', {'code': 0}, {'code': 1}, {'template_id': 0}, {'id': -5},
                    {'template_id': True}, {'component_template_id': '0'}, {'status': 1}):
            with self.assertRaises(api_payload.PayloadError, msg=repr(bad)):
                api_payload.extract_template_id(bad)
        self.assertEqual(api_payload.extract_template_id({'code': 0, 'id': '12'}), '12')
        self.assertEqual(api_payload.extract_template_id({'component_template_id': 99}), '99')
        self.assertEqual(api_payload.extract_template_id({'data': {'template_id': 12}}), '12')

    def test_brand_id_resolution(self):
        self.assertEqual(api_payload.pick_brand_id('无品牌', {}), 596120136)
        data = {'auth_brand_list': [{'brand_id': 1, 'name_cn': '甲', 'name_en': 'JIA'}],
                'brand_list': [{'brand_id': 1054236641, 'name_cn': '', 'name_en': 'ANGE QUYANG'}]}
        self.assertEqual(api_payload.pick_brand_id('ANGE QUYANG', data), 1054236641)
        self.assertEqual(api_payload.pick_brand_id('ange quyang', data), 1054236641)
        self.assertEqual(api_payload.pick_brand_id('甲', data), 1)
        with self.assertRaises(api_payload.PayloadError):
            api_payload.pick_brand_id('不存在', data)

    def test_size_template_payload(self):
        job = fill_plan.build_job(style(), CATEGORY)
        tpl = api_payload.build_size_template(job, CATEGORY, RULE, 'wt1')
        self.assertEqual(tpl['template_type'], 'size_info')
        self.assertEqual(tpl['template_sub_type'], 'clothing')
        self.assertEqual(tpl['category_id'], 1000003351)
        front = json.loads(tpl['component_front_data'])
        self.assertEqual(front['selectedSpecs'], ['身高(cm)', '体重(斤)'])
        self.assertEqual(front['selectedSize'], ['XS', 'S'])
        self.assertEqual(front['configTable'][0], {'size': 'XS', 'specMap': {'身高(cm)': '155~175', '体重(斤)': '80~95'}})
        self.assertEqual(api_payload.extract_template_id(7720105927739654426), '7720105927739654426')
        self.assertEqual(api_payload.extract_template_id({'template_id': '12'}), '12')


if __name__ == '__main__':
    unittest.main()
