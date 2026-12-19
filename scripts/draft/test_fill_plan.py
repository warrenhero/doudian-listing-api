import json
import re
import unittest

import fill_plan

CATEGORY = {'category_id': 1, 'spec': {'dimensions': [
    {'name': '颜色分类', 'values': [{'name': '蓝色', 'group': '蓝色系'}]},
    {'name': '尺码大小', 'values': [{'name': 'XS'}, {'name': 'S'}]}]}, 'properties': [
    {'name': '面料材质', 'input': 'composition', 'allow_custom': True},
    {'name': '品牌', 'input': 'search', 'options': [{'name': '无品牌'}]},
    {'name': '货号', 'input': 'text'},
    {'name': '厚度', 'input': 'single', 'allow_custom': True, 'options': [{'name': '常规款'}]},
    {'name': '风格', 'input': 'multi', 'options': [{'name': '休闲风'}]},
    {'name': '图案', 'input': 'multi', 'options': [{'name': '卡通人物'}]},
    {'name': '里料材质', 'input': 'multi', 'options': [{'name': '棉'}, {'name': '聚氨酯弹性纤维（氨纶）'}]},
    {'name': '版型', 'input': 'single', 'options': [{'name': '宽松型'}]},
]}


def fact(value):
    return {'value': value, 'source_ref': 'base:x', 'origin': 'customer', 'nature': 'real'}


def style(**facts):
    base = {'面料材质': fact({'面料': [{'name': '棉', 'percent': 44.6}, {'name': '低弹丝', 'percent': 55.4}]}),
            '品牌': fact('无品牌'), '货号': fact('wt1'), '厚度': fact('常规款'), '风格': fact(['休闲风']),
            '里料材质': fact(['棉', '氨纶']), '草稿价': fact('99999'), '初始库存': fact('0'),
            '身高': fact([155, 175]), '体重区间': fact({'XS': {'最小': 80, '最大': 95}, 'S': {'最小': 95, '最大': 105}}),
            '首次上新现货发货时间': fact({'小时': 48})}
    base.update({k: fact(v) for k, v in facts.items()})
    return {'style_key': 'wt1', 'facts': base, 'skus': [
        {'merchant_code': 'wt102', 'spec': {'颜色': '蓝色', '尺码': 'S'}},
        {'merchant_code': 'wt101', 'spec': {'颜色': '蓝色', '尺码': 'XS'}}]}


def good_readback():
    return {'fields': {'品牌': {'sel': ['无品牌']}, '货号': {'inp': ['wt1']}, '厚度': {'sel': ['常规款']},
                       '风格': {'sel': ['休闲风']}, '里料材质': {'sel': ['聚氨酯弹性纤维（氨纶）', '棉']},
                       '图案': {}, '版型': {}, '现货发货时间': {'chk': ['48小时']},
                       '订单库存计数': {'chk': ['付款减库存']}, '商品状态': {'chk': ['下架']}},
            'composition': [['棉', '44.6'], ['低弹丝', '55.4']],
            'skus': [{'color': '蓝色', 'size': 'XS', 'price': '99999', 'stock': '0', 'code': 'wt101'},
                     {'color': '蓝色', 'size': 'S', 'price': '99999', 'stock': '0', 'code': 'wt102'}],
            'spec_remarks': {'蓝色': '', 'XS': '80-95斤 卡码往小拍', 'S': '95-105斤 卡码往小拍'},
            'size_rows': {'XS': ['155~175', '80~95', '', ''], 'S': ['155~175', '95~105', '', '']},
            'main_count': 0, 'detail_count': 0}


class BuildJobTest(unittest.TestCase):
    def job(self, **facts):
        return fill_plan.build_job(style(**facts), CATEGORY)

    def by_label(self, job):
        return {f['label']: f for f in job['fields']}

    def test_brand_is_typed_even_when_absent_from_dictionary(self):
        fields = self.by_label(self.job(品牌='ANGE QUYANG'))
        self.assertEqual(['ANGE QUYANG'], fields['品牌']['values'])
        self.assertTrue(fields['品牌'].get('search'))
        self.assertNotIn('品牌', [g['field'] for g in self.job(品牌='ANGE QUYANG')['gaps']])

    def test_age_and_season_are_marked_create_instead_of_gap(self):
        category = {'category_id': 1, 'spec': {'dimensions': [
            {'name': '颜色分类', 'values': [{'name': '蓝色'}]},
            {'name': '尺码大小', 'values': [{'name': 'XS'}]}]}, 'properties': [
            {'name': '适用年龄', 'input': 'single', 'allow_custom': True, 'options': [{'name': '18-24'}]},
            {'name': '适用季节', 'input': 'multi', 'allow_custom': True, 'options': [{'name': '四季'}]},
        ]}
        s = {'style_key': 'x', 'facts': {'适用年龄': fact('18岁以上'), '适用季节': fact(['秋冬'])},
             'skus': [{'merchant_code': 'x1', 'spec': {'颜色': '蓝色', '尺码': 'XS'}}]}
        job = fill_plan.build_job(s, category)
        by_label = {f['label']: f for f in job['fields']}
        self.assertTrue(by_label['适用年龄'].get('create'))
        self.assertTrue(by_label['适用季节'].get('create'))
        self.assertNotIn('适用年龄', [g['field'] for g in job['gaps']])
        self.assertNotIn('适用季节', [g['field'] for g in job['gaps']])

    def test_values_follow_dictionary_and_platform_alias(self):
        fields = self.by_label(self.job())
        self.assertEqual(['常规款'], fields['厚度']['values'])
        self.assertEqual(['棉', '聚氨酯弹性纤维（氨纶）'], fields['里料材质']['values'])
        self.assertEqual('search', fields['品牌']['kind'])

    def test_value_outside_dictionary_is_gap_even_if_custom_allowed(self):
        job = self.job(厚度='常规')
        self.assertNotIn('厚度', self.by_label(job))

    def test_alias_applies_only_when_platform_has_the_standard_name(self):
        standard = dict(CATEGORY, properties=[{'name': '风格', 'input': 'multi', 'options': [{'name': '休闲'}]}])
        self.assertEqual(['休闲'], {f['label']: f for f in fill_plan.build_job(style(), standard)['fields']}['风格']['values'])
        self.assertEqual(['休闲风'], self.by_label(self.job())['风格']['values'])

    def test_value_outside_dictionary_without_standard_name_is_gap(self):
        job = self.job(厚度='常规')
        self.assertIn('厚度', [g['field'] for g in job['gaps']])
        self.assertNotIn('厚度', job['clear'])

    def custom_color_category(self, allow_custom=True, disable_add=False):
        return dict(CATEGORY, spec={'dimensions': [
            {'name': '颜色分类', 'allow_custom': allow_custom,
             'values': [{'name': '蓝色', 'group': '蓝色系'}]},
            {'name': '尺码大小', 'values': [{'name': 'XS'}, {'name': 'S'}]}],
            'limits': {'disable_add': disable_add}})

    def combo_style(self, color='黑色/杏色'):
        s = style()
        s['skus'] = [{'merchant_code': 'wt101', 'spec': {'颜色': color, '尺码': 'S'}}]
        return s

    def test_combo_color_is_custom_when_category_allows_new_values(self):
        job = fill_plan.build_job(self.combo_style(), self.custom_color_category())
        self.assertNotIn('颜色:黑色/杏色', [g['field'] for g in job['gaps']])
        self.assertEqual(job['colors'], ['黑色/杏色'])
        self.assertEqual(job['custom_colors'], ['黑色/杏色'])
        self.assertEqual(job['color_groups']['黑色/杏色'], '')

    def test_combo_color_is_gap_when_category_cannot_add_values(self):
        job = fill_plan.build_job(self.combo_style(), self.custom_color_category(disable_add=True))
        self.assertIn('颜色:黑色/杏色', [g['field'] for g in job['gaps']])
        self.assertEqual(job['custom_colors'], [])

    def test_plain_color_outside_dictionary_stays_gap_even_if_custom_allowed(self):
        job = fill_plan.build_job(self.combo_style('紫色'), self.custom_color_category())
        self.assertIn('颜色:紫色', [g['field'] for g in job['gaps']])
        self.assertEqual(job['custom_colors'], [])

    def test_unconfirmed_thickness_defaults_to_regular(self):
        s = style()
        del s['facts']['厚度']
        job = fill_plan.build_job(s, CATEGORY)
        self.assertEqual(['常规款'], self.by_label(job)['厚度']['values'])
        self.assertNotIn('厚度', job['clear'])

    def test_confirmed_thickness_wins_over_default(self):
        CATEGORY['properties'][3]['options'].append({'name': '薄款'})
        try:
            self.assertEqual(['薄款'], self.by_label(self.job(厚度='薄款'))['厚度']['values'])
        finally:
            CATEGORY['properties'][3]['options'].pop()

    def test_size_remark_is_weight_range_plus_template_sentence(self):
        self.assertEqual({'XS': '80-95斤 卡码往小拍', 'S': '95-105斤 卡码往小拍'}, self.job()['size_remarks'])

    def test_unsourced_select_fields_are_cleared(self):
        self.assertEqual(['图案', '版型'], self.job()['clear'])

    def test_skus_sorted_with_price_stock_code_and_size_chart(self):
        job = self.job()
        self.assertEqual([('XS', 'wt101'), ('S', 'wt102')], [(s['size'], s['code']) for s in job['skus']])
        self.assertEqual(('99999', '0'), (job['skus'][0]['price'], job['skus'][0]['stock']))
        self.assertEqual({'XS': ['155~175', '80~95'], 'S': ['155~175', '95~105']}, job['size_rows'])
        self.assertEqual('48小时', job['shipping'])
        self.assertEqual((['蓝色'], '蓝色系'), (job['colors'], job['color_groups']['蓝色']))

    def test_sizes_follow_erp_rows_instead_of_four_tier_default(self):
        s = style()
        s['skus'] = [{'merchant_code': 'wt103', 'spec': {'颜色': '蓝色', '尺码': 'L'}},
                     {'merchant_code': 'wt102', 'spec': {'颜色': '蓝色', '尺码': 'M'}}]
        s['facts']['体重区间'] = fact({'M': {'最小': 105, '最大': 115}, 'L': {'最小': 115, '最大': 130}})
        job = fill_plan.build_job(s, CATEGORY)
        self.assertEqual(['M', 'L'], [x['size'] for x in job['skus']])
        self.assertEqual(['M', 'L'], list(job['size_rows']))

    def test_unknown_size_is_kept_and_reported_as_gap(self):
        s = style()
        s['skus'] = [{'merchant_code': 'wt199', 'spec': {'颜色': '蓝色', '尺码': '均码'}}]
        job = fill_plan.build_job(s, CATEGORY)
        self.assertEqual(['均码'], [x['size'] for x in job['skus']])
        self.assertIn('体重区间:均码', [g['field'] for g in job['gaps']])

    def test_missing_weight_for_a_sold_size_is_gap(self):
        job = self.job(体重区间={'S': {'最小': 95, '最大': 105}})
        self.assertEqual(['155~175', ''], job['size_rows']['XS'])
        self.assertIn('体重区间:XS', [g['field'] for g in job['gaps']])

    def test_missing_shipping_is_none_and_gap(self):
        s = style()
        del s['facts']['首次上新现货发货时间']
        job = fill_plan.build_job(s, CATEGORY)
        self.assertIsNone(job['shipping'])
        self.assertIn('首次上新现货发货时间', [g['field'] for g in job['gaps']])

    def test_explicit_zero_shipping_is_preserved_and_not_gap(self):
        job = self.job(**{'首次上新现货发货时间': {'小时': 0}})
        self.assertEqual('0小时', job['shipping'])
        self.assertNotIn('首次上新现货发货时间', [g['field'] for g in job['gaps']])

    def test_shipping_24_and_48_hours(self):
        for hours in (24, 48):
            job = self.job(**{'首次上新现货发货时间': {'小时': hours}})
            self.assertEqual(f'{hours}小时', job['shipping'])
            self.assertNotIn('首次上新现货发货时间', [g['field'] for g in job['gaps']])

    def test_invalid_height_types_and_ranges_become_gap_without_wrong_rows(self):
        for bad in ('155-175', ['155', '175'], [155], [175, 155], [155, 155], [0, 175], [True, 175], {'最小': 175, '最大': 155}):
            job = self.job(身高=bad)
            fields = [g['field'] for g in job['gaps']]
            self.assertIn('身高:XS', fields, bad)
            self.assertIn('身高:S', fields, bad)
            self.assertEqual(['', '80~95'], job['size_rows']['XS'], bad)
            self.assertEqual(['', '95~105'], job['size_rows']['S'], bad)

    def test_invalid_weight_types_and_ranges_become_gap_without_remark(self):
        bad_weights = [
            {'XS': '80-95', 'S': {'最小': 95, '最大': 105}},
            {'XS': [80], 'S': {'最小': 95, '最大': 105}},
            {'XS': {'最小': 95, '最大': 80}, 'S': {'最小': 95, '最大': 105}},
            {'XS': {'最小': 80}, 'S': {'最小': 95, '最大': 105}},
            {'XS': {'最小': '80', '最大': '95'}, 'S': {'最小': 95, '最大': 105}},
            {'XS': {'最小': 80, '最大': 80}, 'S': {'最小': 95, '最大': 105}},
        ]
        for weights in bad_weights:
            job = self.job(体重区间=weights)
            self.assertIn('体重区间:XS', [g['field'] for g in job['gaps']], weights)
            self.assertEqual(['155~175', ''], job['size_rows']['XS'], weights)
            self.assertNotIn('XS', job['size_remarks'], weights)
            self.assertIn('S', job['size_remarks'], weights)

    def test_non_dict_weight_fact_becomes_gap_not_crash(self):
        for bad in ('bad', [80, 95], 123):
            job = self.job(体重区间=bad)
            self.assertIn('体重区间:XS', [g['field'] for g in job['gaps']])
            self.assertEqual(['155~175', ''], job['size_rows']['XS'])


class CompareTest(unittest.TestCase):
    def setUp(self):
        self.job = fill_plan.build_job(style(), CATEGORY)

    def diffs(self, readback):
        return [d['field'] for d in fill_plan.compare(self.job, readback)]

    def test_matching_readback_has_no_diff(self):
        self.assertEqual([], self.diffs(good_readback()))

    def test_fulfillment_defaults_are_checked(self):
        self.assertEqual({'stock_count': '付款减库存', 'status': '下架'}, self.job['fulfillment'])
        r = good_readback()
        r['fields']['订单库存计数'] = {'chk': ['下单减库存']}
        r['fields']['商品状态'] = {'chk': ['上架']}
        self.assertEqual(['订单库存计数', '商品状态'], self.diffs(r))

    def test_near_synonym_and_unsourced_prefill_are_diffs(self):
        r = good_readback()
        r['fields']['厚度'] = {'sel': ['常规']}
        r['fields']['图案'] = {'sel': ['卡通人物']}
        self.assertEqual(['厚度', '图案'], self.diffs(r))

    def test_sku_code_size_chart_and_ai_prefilled_measure_are_diffs(self):
        r = good_readback()
        r['skus'][1]['code'] = 'wt101'
        r['size_rows']['XS'] = ['155~175', '80~95', '60', '']
        self.assertEqual(['SKU:蓝色:S', '尺码表:XS'], self.diffs(r))

    def test_extra_and_missing_sizes_are_diffs(self):
        r = good_readback()
        r['skus'] = r['skus'][1:]
        r['size_rows']['M'] = ['', '']
        self.assertEqual(['SKU:蓝色:XS', '尺码表:M'], self.diffs(r))

    def test_size_chart_row_order_is_checked(self):
        r = good_readback()
        r['size_rows'] = {k: r['size_rows'][k] for k in ('S', 'XS')}
        self.assertEqual(['尺码表顺序'], self.diffs(r))

    def test_remark_and_sku_order_are_checked(self):
        rb = good_readback()
        rb['spec_remarks']['XS'] = ''
        rb['skus'].reverse()
        fields = {d['field'] for d in fill_plan.compare(fill_plan.build_job(style(), CATEGORY), rb)}
        self.assertEqual({'规格备注:XS', 'SKU顺序'}, fields)

    def test_spec_value_order_follows_spec_remarks_keys(self):
        rb = good_readback()
        rb['spec_remarks'] = {'蓝色': '', 'S': '95-105斤 卡码往小拍', 'XS': '80-95斤 卡码往小拍'}
        self.assertEqual(['规格顺序'], self.diffs(rb))

    def test_missing_spec_remarks_is_a_diff(self):
        rb = good_readback()
        rb.pop('spec_remarks')
        self.assertIn('规格顺序', self.diffs(rb))

    def test_material_percent_diff(self):
        r = good_readback()
        r['composition'] = [['棉', '100']]
        self.assertEqual(['面料材质'], self.diffs(r))


class RenderTest(unittest.TestCase):
    def test_render_embeds_job_and_mode_without_placeholders(self):
        job = fill_plan.build_job(style(), CATEGORY)
        code = fill_plan.render(job, 'read', 'product_id=1')
        self.assertNotIn('__JOB__', code)
        self.assertNotIn('__MODE__', code)
        self.assertIn(json.dumps('wt101'), code)
        self.assertTrue(code.lstrip().startswith('async (page) =>'))

    def test_render_rejects_unknown_mode(self):
        with self.assertRaises(ValueError):
            fill_plan.render({}, 'save', 'x')

    def test_render_substitutes_each_placeholder_once(self):
        job = {'job_version': 2, 'style_key': '__MODE__/__URL_PART__', 'note': '__JOB__'}
        url_part = '__JOB__/__MODE__'
        code = fill_plan.render(job, 'read', url_part)
        self.assertIn('const JOB = ' + json.dumps(job, ensure_ascii=False) + ';', code)
        self.assertIn('const MODE = "read";', code)
        self.assertIn('const URL_PART = ' + json.dumps(url_part, ensure_ascii=False) + ';', code)

    def test_script_never_clicks_save_or_publish(self):
        code = fill_plan.render({'job_version': 2}, 'fill', 'x')
        for word in ('保存草稿', '发布商品', '发布并'):
            self.assertNotIn(word, code)


MULTI_CATEGORY = {'category_id': 2, 'spec': {'dimensions': [
    {'name': '颜色分类', 'values': [{'name': '蓝色', 'group': '蓝色系'},
                                   {'name': '黑色', 'group': '黑色系'}]},
    {'name': '尺码大小', 'values': [{'name': 'XS'}, {'name': 'S'}]}]},
    'properties': []}


def multi_style():
    return {'style_key': 'wt1', 'facts': {
                '草稿价': fact('99999'), '初始库存': fact('0'),
                '身高': fact([155, 175]),
                '体重区间': fact({'XS': {'最小': 80, '最大': 95}}),
                '首次上新现货发货时间': fact({'小时': 48})},
            'skus': [
                {'merchant_code': 'wt101', 'spec': {'颜色': '蓝色', '尺码': 'S'}},
                {'merchant_code': 'wt100', 'spec': {'颜色': '黑色', '尺码': 'XS'}},
                {'merchant_code': 'wt102', 'spec': {'颜色': '蓝色', '尺码': 'XS'}},
                {'merchant_code': 'wt103', 'spec': {'颜色': '黑色', '尺码': 'S'}}]}


class MultiColorJobTest(unittest.TestCase):
    def test_colors_and_sku_order(self):
        job = fill_plan.build_job(multi_style(), MULTI_CATEGORY)
        self.assertEqual(job['job_version'], 2)
        self.assertEqual(job['colors'], ['蓝色', '黑色'])
        self.assertEqual(job['color_groups']['黑色'], '黑色系')
        self.assertEqual([(s['color'], s['size']) for s in job['skus']],
                         [('蓝色', 'XS'), ('蓝色', 'S'), ('黑色', 'XS'), ('黑色', 'S')])
        self.assertNotIn('color', job)

    def test_duplicate_color_size_rejected(self):
        s = multi_style(); s['skus'].append(dict(s['skus'][0], merchant_code='dup'))
        with self.assertRaises(ValueError):
            fill_plan.build_job(s, MULTI_CATEGORY)

    def test_category_without_color_dimension_rejected(self):
        cat = {'category_id': 3, 'spec': {'dimensions': [{'name': '尺码大小', 'values': []}]},
               'properties': []}
        with self.assertRaises(ValueError):
            fill_plan.build_job(multi_style(), cat)

    def test_dimension_with_empty_values_rejected(self):
        # 配饰类目的「尺码大小」是抓取注入的空维度（values=[]），不能当作支持颜色×尺码
        cat = {'category_id': 4, 'spec': {'dimensions': [
            {'name': '颜色分类', 'values': [{'name': '蓝色'}]},
            {'name': '尺码大小', 'values': []}]}, 'properties': []}
        with self.assertRaises(ValueError):
            fill_plan.build_job(multi_style(), cat)

    def test_empty_size_rejected(self):
        s = multi_style()
        s['skus'] = [{'merchant_code': 'x', 'spec': {'颜色': '蓝色', '尺码': ''}}]
        with self.assertRaises(ValueError):
            fill_plan.build_job(s, MULTI_CATEGORY)

    def test_no_skus_rejected(self):
        s = multi_style()
        s['skus'] = []
        with self.assertRaises(ValueError):
            fill_plan.build_job(s, MULTI_CATEGORY)

    def test_color_group_map_covers_dictionary(self):
        job = fill_plan.build_job(multi_style(), MULTI_CATEGORY)
        self.assertEqual(job['color_group_map'], {'蓝色': '蓝色系', '黑色': '黑色系'})

    def test_color_missing_from_dictionary_is_gap(self):
        s = multi_style()
        s['skus'] = [{'merchant_code': 'x', 'spec': {'颜色': '米白', '尺码': 'S'}}]
        job = fill_plan.build_job(s, MULTI_CATEGORY)
        self.assertEqual(job['color_groups']['米白'], '')
        self.assertIn('颜色:米白', [g['field'] for g in job['gaps']])

    def test_render_rejects_legacy_job(self):
        legacy = {'style_key': 'x', 'color': '蓝色', 'skus': []}
        with self.assertRaises(ValueError):
            fill_plan.render(legacy, 'read', '/create')


class RenderMultiColorTest(unittest.TestCase):
    def test_render_embeds_multi_color_job(self):
        job = fill_plan.build_job(multi_style(), MULTI_CATEGORY)
        code = fill_plan.render(job, 'read', '/create')
        self.assertIn('"colors": ["蓝色", "黑色"]', code)
        self.assertIn('"spec_dims": {"color": "颜色分类", "size": "尺码大小"}', code)
        self.assertIn('"color": "黑色"', code)

    def test_page_script_reads_and_syncs_multi_color(self):
        job = fill_plan.build_job(multi_style(), MULTI_CATEGORY)
        code = fill_plan.render(job, 'fill', '/create')
        self.assertIn('rowSpec', code)
        self.assertIn('syncColors', code)
        self.assertIsNone(re.search(r'JOB\.color_group\b(?!s)', code))

    def test_sort_order_and_color_entry_handle_multi_color(self):
        # 排序按规格 chip 读（多色同尺码重复，行序永远不等）；补色可点已选 chip 打开级联
        job = fill_plan.build_job(multi_style(), MULTI_CATEGORY)
        code = fill_plan.render(job, 'fill', '/create')
        self.assertIn('"color_group_map"', code)
        self.assertIn("Object.keys((await readback()).spec_remarks).filter((k) => want.includes(k))", code)
        self.assertIn('openWith', code)


class CompareMultiColorTest(unittest.TestCase):
    def setUp(self):
        self.job = fill_plan.build_job(multi_style(), MULTI_CATEGORY)

    def readback(self):
        return {
            'fields': {'现货发货时间': {'chk': ['48小时']},
                       '订单库存计数': {'chk': ['付款减库存']}, '商品状态': {'chk': ['下架']}},
            'composition': [],
            'skus': [
                {'color': '蓝色', 'size': 'XS', 'price': '99999', 'stock': '0', 'code': 'wt102'},
                {'color': '蓝色', 'size': 'S', 'price': '99999', 'stock': '0', 'code': 'wt101'},
                {'color': '黑色', 'size': 'XS', 'price': '99999', 'stock': '0', 'code': 'wt100'},
                {'color': '黑色', 'size': 'S', 'price': '99999', 'stock': '0', 'code': 'wt103'}],
            'spec_remarks': {'XS': '80-95斤 卡码往小拍', 'S': '', '蓝色': '', '黑色': ''},
            'size_rows': {'XS': ['155~175', '80~95'], 'S': ['155~175', '']},
            'main_count': 0, 'detail_count': 0}

    def diffs(self, r):
        return [d['field'] for d in fill_plan.compare(self.job, r)]

    def test_matching_multi_readback_has_no_diff(self):
        self.assertEqual([], self.diffs(self.readback()))

    def test_size_chips_before_colors_is_not_a_diff(self):
        # 平台常把后加的颜色排在尺码之后；颜色按集合比，不按位置
        r = self.readback()
        r['spec_remarks'] = {'XS': '80-95斤 卡码往小拍', 'S': '', '黑色': '', '蓝色': ''}
        self.assertEqual([], self.diffs(r))

    def test_page_extra_size_is_not_reported_as_extra_color(self):
        r = self.readback()
        r['spec_remarks']['M'] = ''
        r['skus'].append({'color': '蓝色', 'size': 'M', 'price': '', 'stock': '', 'code': ''})
        self.assertNotIn('颜色集合', self.diffs(r))

    def test_missing_color_is_a_diff(self):
        r = self.readback()
        r['skus'] = [s for s in r['skus'] if s['color'] == '蓝色']
        self.assertIn('颜色集合', self.diffs(r))

    def test_sku_order_is_checked_per_color(self):
        r = self.readback()
        r['skus'][0], r['skus'][1] = r['skus'][1], r['skus'][0]
        self.assertIn('SKU顺序:蓝色', self.diffs(r))


if __name__ == '__main__':
    unittest.main()
