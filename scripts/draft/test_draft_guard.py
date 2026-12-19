#!/usr/bin/env python3
"""Portable synthetic tests. No browser/Lark writes or real customer values."""
import copy,importlib.util,json,unittest
from pathlib import Path
HERE=Path(__file__).resolve().parent
REF=HERE.parents[1]/'references'/'draft'
spec=importlib.util.spec_from_file_location('guard',HERE/'draft_guard.py');g=importlib.util.module_from_spec(spec);spec.loader.exec_module(g)
def fact(v,unit=None):
 d={'value':v,'source_ref':'synthetic-fixture:A1','origin':'customer','nature':'real'}
 if unit:d['unit']=unit
 return d

def packet():
 return {'mode':'draft_only','publish':False,'save_authorized':True,'shop':'虚构测试店','style_key':'SYNTHETIC-1','category':'虚构类目>测试叶子','source_hash':'synthetic','page':{'shop':'虚构测试店','category':'虚构类目>测试叶子','eligibility':'confirmed','blocked':False,'new_or_authorized_draft':True,'fields_complete':True,'fields':[{'key':'neck','label':'领型','type':'enum','context_hash':'ctx','options_complete':True,'options':[{'label':'圆领','id':'fixture1'}]},{'key':'note','type':'text'}]},'facts':{'neck':fact('圆领'),'note':fact('虚构测试文本')},'skus':[{'spec':{'颜色':'测试色','尺码':'S'},'spec_source_ref':'synthetic:A1','spec_options_verified':True,'price':fact(99,'CNY')}]}

def verification():
 expected={'shop':'虚构测试店','style_key':'SYNTHETIC-1','category':'虚构类目>测试叶子','checks':{'title':'测试草稿'}}
 actual={'published':False,'list':{'complete':True,'matches':[{'id':'123','shop':'虚构测试店','status':'待提交'}]},'edit':{'id':'123','shop':'虚构测试店','style_key':'SYNTHETIC-1','category':'虚构类目>测试叶子','url':'https://fxg.jinritemai.com/ffa/g/create?product_id=123&entrance=draft'},'observed':{'title':'测试草稿'}}
 return expected,actual

class Tests(unittest.TestCase):
 def test_any_category_open(self):self.assertTrue(g.plan(packet())['save_attempt_allowed'])
 def test_no_source_no_empty_draft(self):
  p=packet();p['facts']={};p['skus']=[]
  with self.assertRaises(g.GuardError):g.plan(p)
 def test_no_production_claim(self):self.assertFalse(g.plan(packet())['production_ready'])
 def test_publish_rejected(self):
  p=packet();p['publish']=True
  with self.assertRaises(g.GuardError):g.plan(p)
 def test_save_not_authorized(self):
  p=packet();p['save_authorized']=False
  with self.assertRaises(g.GuardError):g.plan(p)
 def test_wrong_shop(self):
  p=packet();p['page']['shop']='wrong'
  with self.assertRaises(g.GuardError):g.plan(p)
 def test_wrong_category(self):
  p=packet();p['page']['category']='wrong'
  with self.assertRaises(g.GuardError):g.plan(p)
 def test_eligibility(self):
  p=packet();p['page']['eligibility']='unknown'
  with self.assertRaises(g.GuardError):g.plan(p)
 def test_formal_goods_rejected(self):
  p=packet();p['page']['new_or_authorized_draft']=False
  with self.assertRaises(g.GuardError):g.plan(p)
 def test_unknown_enum_becomes_gap(self):
  p=packet();p['facts']['neck']=fact('未知')
  self.assertIn('neck',[x['field'] for x in g.plan(p)['gaps']])
 def test_same_label_not_first(self):
  p=packet();p['page']['fields'][0]['options'].append({'label':'圆领','id':'fixture2'})
  self.assertEqual([x['field'] for x in g.plan(p)['allowed_fields']],['note'])
 def test_incomplete_options(self):
  p=packet();p['page']['fields'][0]['options_complete']=False
  self.assertTrue(any(x['field']=='neck' for x in g.plan(p)['gaps']))
 def test_unknown_field_logged(self):
  p=packet();p['facts']['new_field']=fact('foo')
  self.assertTrue(any(x['field']=='new_field' for x in g.plan(p)['gaps']))
 def test_missing_source_never_filled(self):
  p=packet();p['facts']['note'].pop('source_ref')
  self.assertNotIn('note',[x['field'] for x in g.plan(p)['allowed_fields']])
 def test_mock_rejected_as_fact(self):
  p=packet();p['facts']['note']['nature']='mock'
  self.assertNotIn('note',[x['field'] for x in g.plan(p)['allowed_fields']])
 def test_source_conflict(self):
  p=packet();p['source_conflicts']=['two different prices']
  with self.assertRaises(g.GuardError):g.plan(p)
 def test_sku_source_required(self):
  p=packet();p['skus'][0].pop('spec_source_ref')
  with self.assertRaises(g.GuardError):g.plan(p)
 def test_sku_options_required(self):
  p=packet();p['skus'][0]['spec_options_verified']=False
  with self.assertRaises(g.GuardError):g.plan(p)
 def test_blank_stock_no_zero(self):self.assertNotIn('stock',g.plan(packet())['skus'][0])
 def test_explicit_zero_stock(self):
  p=packet();p['skus'][0]['stock']=fact(0,'件')
  self.assertEqual(g.plan(p)['skus'][0]['stock']['value'],'0')
 def test_negative_stock(self):
  p=packet();p['skus'][0]['stock']=fact(-1,'件')
  with self.assertRaises(g.GuardError):g.plan(p)
 def test_bool_stock(self):
  p=packet();p['skus'][0]['stock']=fact(True,'件')
  with self.assertRaises(g.GuardError):g.plan(p)
 def test_wrong_unit(self):
  p=packet();p['skus'][0]['price']=fact(99,'USD')
  with self.assertRaises(g.GuardError):g.plan(p)
 def test_actual_combinations_no_cartesian(self):
  p=packet();p['skus'].append({'spec':{'颜色':'另色','尺码':'M'},'spec_source_ref':'synthetic:A2','spec_options_verified':True})
  self.assertEqual(len(g.plan(p)['skus']),2)
 def test_duplicate_sku(self):
  p=packet();p['skus'].append(copy.deepcopy(p['skus'][0]))
  with self.assertRaises(g.GuardError):g.plan(p)
 def test_erp_not_automatic(self):
  p=packet();p['skus'][0]['merchant_code']=fact('REAL-ERP')
  self.assertNotIn('merchant_code',g.plan(p)['skus'][0])
 def test_range_preserved(self):
  p=packet();p['page']['fields'].append({'key':'weight','type':'range','unit':'斤','minimum':0});p['facts']['weight']=fact([95,105],'斤')
  self.assertEqual(next(x['value'] for x in g.plan(p)['allowed_fields'] if x['field']=='weight'),['95','105'])
 def test_material_sum(self):
  p=packet();p['page']['fields'].append({'key':'fabric','type':'material','material_options_verified':True});p['facts']['fabric']=fact({'面料':[{'name':'棉','percent':99}]})
  with self.assertRaises(g.GuardError):g.plan(p)
 def test_unapproved_mapping_gap(self):
  p=packet();p['facts']['neck']['mapping']={'status':'candidate'}
  self.assertNotIn('neck',[x['field'] for x in g.plan(p)['allowed_fields']])
 def test_confirmed_false_field_not_evidence(self):
  p=packet();p['facts']['note']['confirmed']=False
  out=g.plan(p)
  self.assertNotIn('note',[x['field'] for x in out['allowed_fields']])
  self.assertTrue(any(x['field']=='note' for x in out['gaps']))
 def test_confirmed_true_or_default_field_still_evidence(self):
  for confirmed in (None,True):
   p=packet()
   if confirmed is not None:p['facts']['note']['confirmed']=confirmed
   self.assertIn('note',[x['field'] for x in g.plan(p)['allowed_fields']])
 def test_confirmed_false_sku_fact_not_evidence(self):
  p=packet();p['skus'][0]['price']['confirmed']=False
  out=g.plan(p)
  self.assertNotIn('price',out['skus'][0])
  self.assertTrue(any(x['field'].startswith('SKU:') and x['field'].endswith(':price') for x in out['gaps']))
 def test_approved_mapping(self):
  p=packet();r={'status':'approved','business_confirmed':True,'technical_verified':True,'reviewer':'fixture-user','shop':p['shop'],'category':p['category'],'field':'neck','context_hash':'ctx','mapping':{'一般领':'圆领'}};r['approved_hash']=g.digest(g.rule_content(r));p['facts']['neck']=fact('一般领');p['facts']['neck']['mapping']=r
  self.assertIn('neck',[x['field'] for x in g.plan(p)['allowed_fields']])
 def test_edited_mapping_no_old_approval(self):
  p=packet();r={'status':'approved','business_confirmed':True,'technical_verified':True,'reviewer':'fixture-user','shop':p['shop'],'category':p['category'],'field':'neck','context_hash':'ctx','mapping':{'圆领':'圆领'}};r['approved_hash']=g.digest(g.rule_content(r));r['mapping']['圆领']='其他';p['facts']['neck']['mapping']=r
  self.assertNotIn('neck',[x['field'] for x in g.plan(p)['allowed_fields']])
 def test_running_read_only_recovery(self):self.assertEqual(g.resume('i','h',{'identity_key':'i','state':'running'},[],True),'recover_read_only')
 def test_saving_read_only_recovery(self):self.assertEqual(g.resume('i','h',{'identity_key':'i','state':'saving'},[],True),'recover_read_only')
 def test_unknown_read_only_recovery(self):self.assertEqual(g.resume('i','h',{'identity_key':'i','state':'unknown'},[],True),'recover_read_only')
 def test_missing_saved_no_recreate(self):self.assertEqual(g.resume('i','h',{'identity_key':'i','state':'saved','input_hash':'h','draft_id':'1'},[],True),'hold_prior_draft_missing')
 def test_reuse_saved(self):self.assertEqual(g.resume('i','h',{'identity_key':'i','state':'saved','input_hash':'h','draft_id':'1'},[{'id':'1'}],True),'reuse_verified_draft')
 def test_partial_list_no_create(self):self.assertEqual(g.resume('i','h',None,[],False),'hold_lookup_incomplete')
 def test_existing_candidate_hold(self):self.assertEqual(g.resume('i','h',None,[{'id':'1'}],True),'hold_existing_candidate')
 def test_entity_and_content(self):
  e,a=verification();self.assertTrue(g.verify(e,a)['content_passed'])
 def test_no_checks_no_green(self):
  e,a=verification();e['checks']={}
  with self.assertRaises(g.GuardError):g.verify(e,a)
 def test_missing_actual_is_diff(self):
  e,a=verification();a['observed']={};self.assertFalse(g.verify(e,a)['content_passed'])
 def test_actual_changed_not_expected(self):
  e,a=verification();a['observed']['title']='changed';self.assertFalse(g.verify(e,a)['content_passed'])
 def test_entity_ambiguity(self):
  e,a=verification();a['list']['matches']*=2
  with self.assertRaises(g.GuardError):g.verify(e,a)
 def test_edit_identity_mismatch(self):
  e,a=verification();a['edit']['style_key']='other'
  with self.assertRaises(g.GuardError):g.verify(e,a)
 def test_url_wrong_entrance(self):
  e,a=verification();a['edit']['url']='https://fxg.jinritemai.com/ffa/g/create?product_id=123&entrance=edit'
  with self.assertRaises(g.GuardError):g.verify(e,a)
 def test_published_rejects(self):
  e,a=verification();a['published']=True
  with self.assertRaises(g.GuardError):g.verify(e,a)
 def test_portable_skill(self):
  files=[p for d in (HERE.parent, REF) for p in d.glob('*') if p.is_file() and p.suffix in ('.md','.json','.py') and not p.name.startswith('test_')]
  content='\n'.join(p.read_text(encoding='utf-8') for p in files)
  self.assertNotIn('/Users/',content)
  self.assertNotIn('reczz',content)
  receiver=json.loads((REF/'feedback-receiver.json').read_text(encoding='utf-8'))
  self.assertTrue(receiver['no_customer_base_binding'])
  self.assertFalse(receiver['default_enabled'])
 def test_schema_primary(self):
  schema=json.loads((REF/'lab-base-schema.json').read_text(encoding='utf-8'));self.assertTrue(all(t['fields'][0]['type']=='text' for t in schema['tables'].values()))
if __name__=='__main__':unittest.main(verbosity=2)
