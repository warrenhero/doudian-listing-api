#!/usr/bin/env python3
"""Synthetic rule/coverage tests: no network or actual account modifications."""
import copy,importlib.util,json,unittest
from pathlib import Path
HERE=Path(__file__).resolve().parent
REF=HERE.parents[1]/'references'/'draft'
def load(name):
 sp=importlib.util.spec_from_file_location(name,HERE/f'{name}.py');m=importlib.util.module_from_spec(sp);sp.loader.exec_module(m);return m
g=load('draft_guard');b=load('business_rules');old=load('test_draft_guard');chart=load('render_size_chart')
def customer():
 p=old.packet();r=json.loads((REF/'ange-business-profile.json').read_text(encoding='utf-8'));p['customer_profile']=r;p['profile_acceptance']={'enabled':True,'profile':r['profile'],'version':r['version'],'source_ref':'fixture:confirmed-policy','shop':p['shop'],'price_and_code_linkage_disclosed':True,'size_template_confirmed':True,'height_template_confirmed':True};p['skus'][0].update(product_code='001-S',product_code_source_ref='fixture:C2',weight_raw='95-105斤 卡码往小拍',weight_source_ref='fixture:H2');return p
class Rules(unittest.TestCase):
 def test_profile_requires_adoption(self):
  p=customer();p['profile_acceptance']['enabled']=False
  with self.assertRaises(b.RuleError):b.apply(p)
 def test_profile_wrong_shop(self):
  p=customer();p['profile_acceptance']['shop']='other'
  with self.assertRaises(b.RuleError):b.apply(p)
 def test_linkage_disclosure(self):
  p=customer();p['profile_acceptance']['price_and_code_linkage_disclosed']=False
  with self.assertRaises(b.RuleError):b.apply(p)
 def test_price_rule_and_unit(self):self.assertEqual(b.apply(customer())['skus'][0]['price']['value'],99999)
 def test_price_cny(self):self.assertEqual(b.apply(customer())['skus'][0]['price']['unit'],'CNY')
 def test_code_exact(self):self.assertEqual(b.apply(customer())['skus'][0]['merchant_code']['value'],'001-S')
 def test_code_source_required(self):
  p=customer();p['skus'][0].pop('product_code_source_ref')
  with self.assertRaises(b.RuleError):b.apply(p)
 def test_code_missing_question(self):
  p=customer();p['skus'][0].pop('product_code');self.assertIn('商家编码',[x['field'] for x in b.apply(p)['business_rule_gaps']])
 def test_source_weight_priority(self):self.assertEqual(b.apply(customer())['skus'][0]['weight_range']['value'],[95,105])
 def test_structured_override_priority(self):
  p=customer();p['skus'][0]['weight_range']=old.fact([98,111],'斤');self.assertEqual(b.apply(p)['skus'][0]['weight_range']['value'],[98,111])
 def test_fallback_meeting_s90(self):
  p=customer();p['skus'][0].pop('weight_raw');self.assertEqual(b.apply(p)['skus'][0]['weight_range']['value'],[90,105])
 def test_special_weight_priority(self):
  p=customer();p['skus'][0]['weight_raw']='97-112斤 本款';self.assertEqual(b.apply(p)['skus'][0]['weight_range']['value'],[97,112])
 def test_remark_verbatim(self):self.assertEqual(b.apply(customer())['skus'][0]['size_remark']['value'],'95-105斤 卡码往小拍')
 def test_height_range(self):self.assertEqual(b.apply(customer())['skus'][0]['height_range']['value'],[155,175])
 def test_height_exception_kept(self):
  p=customer();p['skus'][0]['height_range']=old.fact([160,170],'cm');self.assertEqual(b.apply(p)['skus'][0]['height_range']['value'],[160,170])
 def test_height_exception_invalid_rejected(self):
  bads=[
   {'value':[160,170],'unit':'cm'},
   {'value':[160,170],'unit':'cm','source_ref':''},
   {'value':[160,170],'source_ref':'fixture:H3'},
   {'value':[160,170],'unit':'斤','source_ref':'fixture:H3'},
   {'value':[160],'unit':'cm','source_ref':'fixture:H3'},
   {'value':[160,165,170],'unit':'cm','source_ref':'fixture:H3'},
   {'value':'160-170','unit':'cm','source_ref':'fixture:H3'},
   {'value':[170,160],'unit':'cm','source_ref':'fixture:H3'},
   {'value':[160,160],'unit':'cm','source_ref':'fixture:H3'},
   {'value':[float('nan'),170],'unit':'cm','source_ref':'fixture:H3'},
   {'value':[float('inf'),170],'unit':'cm','source_ref':'fixture:H3'},
   {'value':[True,170],'unit':'cm','source_ref':'fixture:H3'},
   {'value':['160','abc'],'unit':'cm','source_ref':'fixture:H3'},
   {'value':[None,170],'unit':'cm','source_ref':'fixture:H3'},
  ]
  for bad in bads:
   p=customer();p['skus'][0]['height_range']=bad
   with self.assertRaises(b.RuleError,msg=repr(bad)):b.apply(p)
 def test_no_stock_invented(self):self.assertNotIn('stock',b.apply(customer())['skus'][0])
 def test_range_no_midpoint(self):self.assertEqual(b.weight_range('80–95斤 卡码往小拍'),[80,95])
 def test_range_invalid(self):
  with self.assertRaises(b.RuleError):b.weight_range('130-80斤')
 def test_approved_code_passes_guard(self):self.assertEqual(g.plan(b.apply(customer()))['skus'][0]['merchant_code']['value'],'001-S')
 def test_weight_guard(self):self.assertEqual(g.plan(b.apply(customer()))['skus'][0]['weight_range']['value'],['95','105'])
 def test_custom_needs_authorization(self):
  p=old.packet();p['facts']['neck']=old.fact('自然领');p['page']['fields'][0]['allow_custom']=True;self.assertFalse(g.plan(p)['custom_actions'])
 def custom(self):
  p=old.packet();p['facts']['neck']=old.fact('自然领');p['page']['fields'][0].update(allow_custom=True,custom_entry_source_ref='fixture:ui-new');p['custom_option_authorization']={'enabled':True,'shop':p['shop'],'source_ref':'fixture:adopted'};return p
 def test_custom_is_action_not_filled(self):
  o=g.plan(self.custom());self.assertTrue(o['custom_actions']);self.assertFalse(o['save_attempt_allowed']);self.assertNotIn('neck',[x['field'] for x in o['allowed_fields']])
 def test_custom_exact_preferred(self):
  p=self.custom();p['facts']['neck']=old.fact('圆领');self.assertFalse(g.plan(p)['custom_actions'])
 def test_custom_no_qualification_bypass(self):
  p=self.custom();p['page']['fields'][0]['custom_identity_or_qualification']=True;self.assertFalse(g.plan(p)['custom_actions'])
 def test_ambiguity_not_new(self):
  p=self.custom();p['facts']['neck']=old.fact('圆领');p['page']['fields'][0]['options'].append({'label':'圆领','id':'other'});self.assertFalse(g.plan(p)['custom_actions'])
 def test_spec_image_matching(self):
  p=old.packet();p['skus'][0]['spec_image']=dict(old.fact({'hash':'synthetic'}),style_key=p['style_key'],color='测试色');self.assertIn('spec_image',g.plan(p)['skus'][0])
 def test_spec_image_wrong_color(self):
  p=old.packet();p['skus'][0]['spec_image']=dict(old.fact({'hash':'synthetic'}),style_key=p['style_key'],color='other');self.assertNotIn('spec_image',g.plan(p)['skus'][0])
 def test_coverage_no_hidden_omission(self):
  e,a=old.verification();e['required_coverage']=[{'key':'price','has_source':True}];self.assertFalse(g.verify(e,a)['coverage_complete'])
 def test_pending_must_ask(self):
  e,a=old.verification();e['required_coverage']=[{'key':'brand','has_source':True}];a['coverage']={'brand':{'status':'pending_customer','reason':'no exact','evidence_ref':'fixture:ui'}};self.assertFalse(g.verify(e,a)['coverage_complete'])
 def test_pending_asked_not_complete_business(self):
  e,a=old.verification();e['required_coverage']=[{'key':'brand','has_source':True}];a['coverage']={'brand':{'status':'pending_customer','reason':'no exact','evidence_ref':'fixture:ui','asked':True,'question_ref':'fixture:question'}};o=g.verify(e,a);self.assertTrue(o['coverage_complete']);self.assertFalse(o['business_complete'])
 def test_coverage_matching(self):
  e,a=old.verification();e['required_coverage']=[{'key':'title','has_source':True}];a['coverage']={'title':{'status':'filled_verified','evidence_ref':'fixture:independent'}};self.assertTrue(g.verify(e,a)['business_complete'])
 def test_source_not_missing(self):
  e,a=old.verification();e['required_coverage']=[{'key':'title','has_source':True}];a['coverage']={'title':{'status':'source_missing','reason':'none','evidence_ref':'fixture'}};self.assertFalse(g.verify(e,a)['coverage_complete'])
 def test_size_chart_missing_no_invent(self):
  with self.assertRaises(ValueError):chart.validate({'columns':[{'key':'waist','label':'腰围','unit':'cm'}],'rows':[{'size':'S','source_ref':'fixture'}]})
 def test_paused_cannot_plan(self):
  p=old.packet();p['execution_paused']=True
  with self.assertRaises(g.GuardError):g.plan(p)
 def test_saved_pending_read_only(self):self.assertEqual(g.resume('i','h',{'identity_key':'i','state':'saved_pending_verify'},[],True),'recover_read_only')
 def test_required_image_missing_blocks(self):
  p=old.packet();p['page']['color_spec_image_required']=True;self.assertFalse(g.plan(p)['save_attempt_allowed'])
 def test_required_image_wrong_ratio(self):
  p=old.packet();p['page']['color_spec_image_required']=True;p['skus'][0]['spec_image']=dict(old.fact({'hash':'synthetic','aspect_ratio':'3:4'}),style_key=p['style_key'],color='测试色');self.assertFalse(g.plan(p)['save_attempt_allowed'])
 def test_required_image_square_source(self):
  p=old.packet();p['page']['color_spec_image_required']=True;p['skus'][0]['spec_image']=dict(old.fact({'hash':'synthetic','aspect_ratio':'1:1'}),style_key=p['style_key'],color='测试色');self.assertTrue(g.plan(p)['save_attempt_allowed'])
 def test_brand_missing_blocks(self):
  p=old.packet();p['page']['fields'][0]['brand_exact_required']=True;p['facts']['neck']=old.fact('不存在品牌');self.assertFalse(g.plan(p)['save_attempt_allowed'])
 def test_brand_exact_only(self):
  p=old.packet();p['page']['fields'][0]['brand_exact_required']=True;self.assertTrue(g.plan(p)['save_attempt_allowed'])
 def test_must_fill_no_customer_skip(self):
  e,a=old.verification();e['required_coverage']=[{'key':'spec_image','must_fill':True}];a['coverage']={'spec_image':{'status':'customer_skip','reason':'skip','decision_ref':'fixture:old','evidence_ref':'fixture'}};self.assertFalse(g.verify(e,a)['coverage_complete'])
 def test_size_chart_range_valid(self):self.assertTrue(chart.validate({'columns':[{'key':'weight','label':'体重','unit':'斤'}],'rows':[{'size':'S','source_ref':'fixture','weight':[95,105]}]}))
if __name__=='__main__':unittest.main(verbosity=2)
