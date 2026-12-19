#!/usr/bin/env python3
"""Synthetic whole-size/media regression tests. No customer data or browser writes."""
import copy,unittest
import size_media_rules as m
from test_draft_guard import packet,fact
import draft_guard as g

def sample():
 p=packet();p.update(full_style_skus_complete=True,full_style_source_ref='fixture:all',brand='B',all_style_colors=['red'],all_style_colors_complete=True,all_style_colors_source_ref='fixture:colors')
 p['full_style_skus']=[{'style_key':p['style_key'],'spec':{'颜色':'red','尺码':s},'spec_source_ref':'fixture:'+s,'height_range':fact([155,175],'cm'),'weight_range':fact(w,'斤')} for s,w in [('L',[115,130]),('XS',[80,95]),('M',[105,115]),('S',[95,105])]]
 return p

def asset(role,**kw):
 base={'role':role,'hash':role,'source_ref':'fixture:asset','scope':'common','enabled':True,'use_authorization_ref':'fixture:use'}
 if role in ('logo','detail','model_size'):base.update(scope='style',style_key='SYNTHETIC-1')
 if role=='logo':base.update(colors=['red'],layout='single')
 return dict(base,**kw)
class Tests(unittest.TestCase):
 def test_full_sizes_not_sale_s(self):self.assertEqual([r['size'] for r in m.style_sizes(sample())['rows']],['XS','S','M','L'])
 def test_sale_unchanged(self):
  p=sample();before=copy.deepcopy(p['skus']);m.style_sizes(p);self.assertEqual(p['skus'],before)
 def test_source_incomplete(self):
  p=sample();p['full_style_skus_complete']=False;self.assertFalse(m.style_sizes(p)['ready'])
 def test_source_missing(self):
  p=sample();p.pop('full_style_source_ref');self.assertFalse(m.style_sizes(p)['ready'])
 def test_wrong_style_rejected(self):
  p=sample();p['full_style_skus'][0]['style_key']='other'
  with self.assertRaises(m.LayoutError):m.style_sizes(p)
 def test_color_dedup(self):
  p=sample();r=copy.deepcopy(p['full_style_skus'][0]);r['spec']['颜色']='blue';p['full_style_skus'].append(r);self.assertEqual(len(m.style_sizes(p)['rows']),4)
 def test_color_weight_conflict(self):
  p=sample();r=copy.deepcopy(p['full_style_skus'][0]);r['weight_range']=fact([120,135],'斤');p['full_style_skus'].append(r)
  with self.assertRaises(m.LayoutError):m.style_sizes(p)
 def test_partial_measurements_keep_size(self):
  p=sample();p['full_style_skus'][0].pop('weight_range');o=m.style_sizes(p);self.assertEqual(len(o['rows']),4);self.assertTrue(o['gaps'])
 def test_numeric_sort(self):
  p=sample();p['skus']=[]
  for r,s in zip(p['full_style_skus'],['40','36','38','37']):r['spec']['尺码']=s
  self.assertEqual([r['size'] for r in m.style_sizes(p)['rows']],['36','37','38','40'])
 def test_unknown_mixed_ask(self):
  p=sample();p['full_style_skus'][0]['spec']['尺码']='均码';self.assertFalse(m.style_sizes(p)['ready'])
 def test_invalid_unit(self):
  p=sample();p['full_style_skus'][0]['weight_range']['unit']='kg'
  with self.assertRaises(m.LayoutError):m.style_sizes(p)
 def test_no_range_midpoint(self):self.assertEqual(m.style_sizes(sample())['rows'][2]['weight_range']['value'],[105,115])
 def test_guard_assistant_sale_scope(self):self.assertEqual(len(g.plan(sample())['size_assistant']['rows']),1)
 def test_guard_required_no_sale_size(self):
  p=sample();p['skus']=[];p['page']['size_assistant_required']=True;self.assertFalse(g.plan(p)['save_attempt_allowed'])
 def test_assistant_only_requested_s(self):self.assertEqual([x['size'] for x in m.sizes(sample())['rows']],['S'])
 def test_assistant_full_sale_all(self):
  p=sample();p['skus']=copy.deepcopy(p['full_style_skus']);self.assertEqual([x['size'] for x in m.sizes(p)['rows']],['XS','S','M','L'])
 def test_new_media_order(self):
  p=sample();p['media_assets']=[asset(r) for r in reversed(m.DETAIL_ORDER)];p['media_assets'][-1]['layout']='single';self.assertEqual([x['role'] for x in m.media(p)['ordered']],m.DETAIL_ORDER)
 def test_detail_order_matches_documented_eight_steps(self):
  self.assertEqual(len(m.DETAIL_ORDER),8)
  self.assertEqual(m.DETAIL_ORDER,['model_size','logo','hint','detail','warranty','presale','washing','care'])
 def test_documented_eight_step_order_input_accepted(self):
  p=sample();p['media_assets']=[asset(r) for r in m.DETAIL_ORDER]
  p['detail_order']=['model_size','logo','hint','detail','warranty','presale','washing','care']
  self.assertEqual([x['role'] for x in m.media(p)['ordered']],p['detail_order'])
 def test_custom_order_rejects_missing_or_unknown_role(self):
  for bad in (m.DETAIL_ORDER[:-1], m.DETAIL_ORDER[:-1]+['unknown'], m.DETAIL_ORDER+['notice']):
   p=sample();p['media_assets']=[];p['detail_order']=bad
   with self.assertRaises(m.LayoutError):m.media(p)
 def test_legacy_aliases_and_fur_notice_compat(self):
  p=sample()
  p['media_assets']=[asset('care_cover',hash='c1'),asset('material_care',hash='c2',materials=['羊毛']),asset('fur_notice',hash='f1')]
  p['confirmed_materials']=['羊毛']
  ordered=m.media(p)['ordered']
  self.assertEqual([x['hash'] for x in ordered],['c1','c2'])
  self.assertNotIn('fur_notice',[x['role'] for x in ordered])
 def test_legacy_fur_notice_not_in_default_order(self):
  p=sample();p['media_assets']=[asset('fur_notice',hash='f1')]
  self.assertEqual(m.media(p)['ordered'],[])
 def test_missing_style_images_still_common(self):
  p=sample();p['media_assets']=[asset('presale'),asset('washing')];o=m.media(p);self.assertEqual(len(o['ordered']),2);self.assertTrue(o['gaps'])
 def test_wrong_brand_skipped(self):
  p=sample();p['media_assets']=[asset('care_cover',brands=['other'])];self.assertEqual(m.media(p)['ordered'],[])
 def test_brand_use_scope_confirmed(self):
  p=sample();p['media_assets']=[asset('care_cover',brands=['other'],brand_use_confirmation_ref='fixture:approval')];self.assertEqual(len(m.media(p)['ordered']),1)
 def test_insurance_not_invented(self):
  p=sample();p['media_assets']=[asset('warranty',requires_shipping_insurance=True)];self.assertEqual(m.media(p)['ordered'],[])
 def test_insurance_actual(self):
  p=sample();p['shipping_insurance_confirmed']=True;p['media_assets']=[asset('warranty',requires_shipping_insurance=True)];self.assertEqual(len(m.media(p)['ordered']),1)
 def test_template_never_fact(self):
  p=sample();p['media_assets']=[asset('model_size',scope='template')];self.assertEqual(m.media(p)['ordered'],[])
 def test_other_product_picture_skipped(self):
  p=sample();p['media_assets']=[asset('detail',scope='style',style_key='other')];self.assertEqual(m.media(p)['ordered'],[])
 def test_disabled_duplicate_skipped(self):
  p=sample();p['media_assets']=[asset('fur_notice',enabled=False)];self.assertEqual(m.media(p)['ordered'],[])
 def test_hash_dedup(self):
  p=sample();p['media_assets']=[asset('presale',hash='same'),asset('washing',hash='same')];self.assertEqual(len(m.media(p)['ordered']),1)
 def test_multi_color_even_one_sell(self):
  p=sample();p['all_style_colors']=['red','blue'];p['media_assets']=[asset('logo',layout='single'),asset('logo',layout='multi',hash='multi',colors=['red','blue'])];self.assertEqual(m.media(p)['ordered'][0]['layout'],'multi')
 def test_multiple_detail_order_required(self):
  p=sample();p['media_assets']=[asset('detail',hash='1'),asset('detail',hash='2')]
  with self.assertRaises(m.LayoutError):m.media(p)
 def test_multiple_detail_order(self):
  p=sample();p['media_assets']=[asset('detail',hash='1',source_order=2),asset('detail',hash='2',source_order=1)];self.assertEqual(m.media(p)['ordered'][0]['hash'],'2')
 def test_no_generation(self):self.assertFalse(m.media(sample())['auto_generate_images'])
 def test_common_needs_use_rule(self):
  p=sample();a=asset('presale');a.pop('use_authorization_ref');p['media_assets']=[a];self.assertEqual(m.media(p)['ordered'],[])
 def test_material_condition(self):
  p=sample();p['media_assets']=[asset('material_care',materials=['羊毛'])];self.assertFalse(m.media(p)['ordered']);p['confirmed_materials']=['羊毛'];self.assertEqual(len(m.media(p)['ordered']),1)
 def test_common_model_image_rejected(self):
  p=sample();p['media_assets']=[asset('model_size',scope='common')];self.assertEqual(m.media(p)['ordered'],[])
 def test_logo_all_colors_required(self):
  p=sample();p['all_style_colors']=['red','blue'];p['media_assets']=[asset('logo',layout='multi',colors=['red'])];self.assertEqual(m.media(p)['ordered'],[])
 def test_size_coverage_created(self):self.assertIn('size_assistant',[x['key'] for x in g.plan(sample())['required_coverage']])
 def test_common_media_must_fill_coverage(self):
  p=sample();p['media_assets']=[asset('washing')];self.assertTrue(next(x for x in g.plan(p)['required_coverage'] if x['key']=='detail_media')['must_fill'])
 def test_full_rule_expansion(self):
  from test_rule_updates import customer
  import business_rules as b
  p=customer();p['full_style_skus']=copy.deepcopy(p['skus']);p['full_style_skus'][0]['spec']['尺码']='M';p['full_style_skus'][0]['weight_raw']='105-115斤 卡码往小拍';o=b.apply(p);self.assertEqual(o['full_style_skus'][0]['weight_range']['value'],[105,115]);self.assertEqual(len(o['skus']),1)
if __name__=='__main__':unittest.main(verbosity=2)
