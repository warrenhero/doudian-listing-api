import unittest,copy
from declarative_rules import seal,resolve,RuleError,validate
from base_gateway import merge_plan,BaseError,normalize_rules
from control_engine import Engine,ControlError

def rule(**kw):
 d={'id':'r','key':'x','op':'default','scope':'category','scope_value':'cat','source_ref':'customer confirmation','priority':1,'value':'a','state':'active','business_confirmed':True,'interpreter_verified':True};d.update(kw);return seal(d)
class Rules(unittest.TestCase):
 def test_default(self):self.assertEqual(resolve([rule()],{'category':'cat'},{})['facts']['x']['value'],'a')
 def test_confirmed_fact_priority(self):self.assertEqual(resolve([rule()],{'category':'cat'},{'x':{'value':'b','confirmed':True}})['facts']['x']['value'],'b')
 def test_unconfirmed_not_overwrite_default(self):self.assertEqual(resolve([rule()],{'category':'cat'},{'x':{'value':'b'}})['facts']['x']['value'],'b')
 def test_conflict(self):self.assertTrue(resolve([rule(),rule(id='r2')],{'category':'cat'},{})['gaps'])
 def test_wrong_scope(self):self.assertFalse(resolve([rule()],{'category':'other'},{})['facts'])
 def test_hash_change(self):
  r=rule();r['value']='changed';self.assertTrue(resolve([r],{'category':'cat'},{})['gaps'])
 def test_unknown_condition(self):self.assertTrue(resolve([rule(conditions=[{'field':'m','op':'eq','value':'wool'}])],{'category':'cat'},{})['gaps'])
 def test_unknown_higher_priority_rule_blocks_lower_matching_rule(self):
  high=rule(id='high',priority=5,conditions=[{'field':'m','op':'eq','value':'wool'}])
  low=rule(id='low',priority=1,value='fallback')
  res=resolve([low,high],{'category':'cat'},{})
  self.assertNotIn('x',res['facts'])
  self.assertTrue(any(g.get('key')=='x' and g.get('kind')=='fact_missing' for g in res['gaps']))
 def test_unknown_same_priority_rule_blocks_lower_matching_rule(self):
  unknown=rule(id='unknown',priority=1,conditions=[{'field':'m','op':'eq','value':'wool'}])
  low=rule(id='low',priority=0,value='fallback')
  res=resolve([low,unknown],{'category':'cat'},{})
  self.assertNotIn('x',res['facts'])
  self.assertTrue(any(g.get('key')=='x' and g.get('kind')=='fact_missing' for g in res['gaps']))
 def test_unknown_lower_priority_does_not_block_confirmed_higher_rule(self):
  high=rule(id='high',priority=5,value='high')
  unknown=rule(id='unknown',priority=1,conditions=[{'field':'m','op':'eq','value':'wool'}])
  res=resolve([unknown,high],{'category':'cat'},{})
  self.assertEqual(res['facts']['x']['value'],'high')
  self.assertTrue(any(g.get('key')=='x' and g.get('kind')=='fact_missing' for g in res['gaps']))
 def test_confirmed_higher_rule_false_allows_lower_rule(self):
  high=rule(id='high',priority=5,value='high',conditions=[{'field':'m','op':'eq','value':'wool'}])
  low=rule(id='low',priority=1,value='low')
  res=resolve([high,low],{'category':'cat'},{'m':{'value':'cotton'}})
  self.assertEqual(res['facts']['x']['value'],'low')
 def test_non_dict_rule_and_condition_raise_rule_error(self):
  for bad in ([],'x',None,{'op':'default'}):
   with self.assertRaises(RuleError):validate(bad)
  with self.assertRaises(RuleError):resolve([[]],{'category':'cat'},{})
  with self.assertRaises(RuleError):validate(rule(conditions=['not-dict']))
  with self.assertRaises(RuleError):validate(rule(conditions={'field':'m','op':'eq'}))
  with self.assertRaises(RuleError):resolve([rule(conditions=['not-dict'])],{'category':'cat'},{})
  with self.assertRaises(RuleError):validate(rule(op='template',parts=['not-dict']))
 def test_unknown_op(self):
  with self.assertRaises(RuleError):resolve([rule(op='python')],{}, {})
 def test_map(self):self.assertEqual(resolve([rule(op='map',source_field='src',mapping={'常规':'常规款'})],{'category':'cat'},{'src':{'value':'常规','source_ref':'A1'}})['facts']['x']['value'],'常规款')
 def test_template_missing(self):self.assertTrue(resolve([rule(op='template',parts=[{'field':'none'}])],{'category':'cat'},{})['gaps'])
 def test_category_rule_shop_bound(self):self.assertFalse(resolve([rule(shop='A')],{'category':'cat','shop':'B'},{})['facts'])
 def test_page_mode_bound(self):self.assertFalse(resolve([rule(page_mode='create')],{'category':'cat','page_mode':'edit'},{})['facts'])
 def test_candidate_not_active(self):self.assertFalse(resolve([rule(state='candidate')],{'category':'cat'},{})['facts'])
 def test_merge_no_overwrite(self):self.assertTrue(merge_plan([{'code':'1','x':'new'}],[{'code':'1','x':'old','record_id':'r'}],'code')['conflicts'])
 def test_merge_new(self):self.assertEqual(len(merge_plan([{'code':'1'}],[],'code')['create_records']),1)
 def test_merge_duplicate(self):
  with self.assertRaises(BaseError):merge_plan([{'code':'1'},{'code':'1'}],[],'code')
 def test_normalize_inactive(self):self.assertEqual(normalize_rules([{'引擎配置JSON':'{"id":"r"}','状态':['待审核']}])[0]['state'],'candidate')
class Controls(unittest.TestCase):
 def setUp(self):self.e=Engine(write=True);self.field={'type':'text','label':'货号','ref':'n1'}
 def _fill(self,field=None,value='x',source='A1',**kw):
  return self.e.fill(field or self.field,value,source,inputs=kw.pop('inputs',[{'ref':'i1','value':''}]),**kw)
 def test_text(self):
  p=self._fill();self.assertEqual([s['tool'] for s in p['steps']],['browser_type'])
  self.assertEqual(p['steps'][0]['args']['text'],'x');self.assertTrue(p['readback'])
 def test_same_value_not_rewritten(self):self.assertEqual(self._fill(inputs=[{'ref':'i1','value':'x'}])['steps'],[])
 def test_no_source(self):
  with self.assertRaises(ControlError):self._fill(source='')
 def test_read_only(self):
  with self.assertRaises(ControlError):Engine().fill(self.field,'x','A1',inputs=[{'ref':'i1','value':''}])
 def test_publish_block(self):
  with self.assertRaises(ControlError):self._fill(dict(self.field,label='发布商品'))
 def test_save_draft_block(self):
  with self.assertRaises(ControlError):self._fill(dict(self.field,label='保存草稿'))
 def test_unknown_type(self):
  with self.assertRaises(ControlError):self._fill(dict(self.field,type='javascript'))
 def test_missing_container(self):
  with self.assertRaises(ControlError):self._fill({'type':'text','label':'货号'})
 def test_inputs_unpaired(self):
  with self.assertRaises(ControlError):self._fill(inputs=[])
 def test_disabled_input(self):
  with self.assertRaises(ControlError):self._fill(inputs=[{'ref':'i1','value':'','disabled':True}])
 def test_range_needs_two_increasing(self):
  f=dict(self.field,type='range');pairs=[{'ref':'a','value':''},{'ref':'b','value':''}]
  self.assertEqual(len(self.e.fill(f,['70','120'],'A1',inputs=pairs)['steps']),2)
  with self.assertRaises(ControlError):self.e.fill(f,['120','70'],'A1',inputs=pairs)
  with self.assertRaises(ControlError):self.e.fill(f,['70','120'],'A1',inputs=pairs[:1])
 def test_range_rejects_invalid_endpoints(self):
  f=dict(self.field,type='range');pairs=[{'ref':'a','value':''},{'ref':'b','value':''}]
  bads=[('70-120'),(None,120),('abc',120),(True,120),(float('nan'),120),(70,float('inf')),('NaN',120),(70,70),(None,None),([70,120],)]
  for bad in bads:
   with self.assertRaises(ControlError,msg=repr(bad)):self.e.fill(f,list(bad) if isinstance(bad,tuple) else bad,'A1',inputs=pairs)
 def test_duplicate_option(self):
  with self.assertRaises(ControlError):self.e.choose(self.field,'a',[{'title':'a','ref':'n1'},{'title':'a','ref':'n2'}],True)
 def test_incomplete_menu(self):
  with self.assertRaises(ControlError):self.e.choose(self.field,'a',[{'title':'a','ref':'n1'}],False)
 def test_choose_exact(self):
  p=self.e.choose(self.field,'a',[{'title':'a','ref':'n1','visible':True,'id':'fixture-id'}],True)
  self.assertEqual([s['args']['ref'] for s in p['steps']],['n1'])
 def test_choose_skips_already_selected(self):
  p=self.e.choose(self.field,'a',[{'title':'a','ref':'n1','visible':True,'id':'fixture-id','aria-selected':'true'}],True)
  self.assertEqual(p['steps'],[])
 def test_option_id_missing(self):
  with self.assertRaises(ControlError):self.e.choose(self.field,'a',[{'title':'a','ref':'n1','visible':True}],True)
 def test_unit(self):
  with self.assertRaises(ControlError):self._fill(dict(self.field,unit='cm'),'3',unit='斤')
 def test_attach_unique(self):
  t={'url':'u','shop':'5号店','new_or_authorized_draft':True}
  p=self.e.attach(t,[{'index':2,'url':'u'}],{'url':'u','text':'抖店 5号店'})
  self.assertEqual([s['tool'] for s in p['steps']],['browser_tabs','browser_snapshot'])
 def test_attach_duplicate_tab(self):
  t={'url':'u'}
  with self.assertRaises(ControlError):self.e.attach(t,[{'index':1,'url':'u'},{'index':2,'url':'u'}],{'url':'u'})
 def test_attach_shop_mismatch(self):
  with self.assertRaises(ControlError):self.e.attach({'url':'u','shop':'5号店'},[{'index':1,'url':'u'}],{'url':'u','text':'1号店'})
 def test_attach_write_scope(self):
  with self.assertRaises(ControlError):self.e.attach({'url':'u'},[{'index':1,'url':'u'}],{'url':'u'})
 def test_upload(self):
  f={'type':'attachment','label':'规格图','ref':'n1'}
  p=self.e.upload(f,'C:/a.png','A1',[],'k',[{'ref':'f1'}])
  self.assertEqual(p['steps'][0]['tool'],'browser_file_upload');self.assertTrue(p['do_not_repeat'])
 def test_upload_already_present(self):
  f={'type':'attachment','label':'规格图','ref':'n1'}
  self.assertEqual(self.e.upload(f,'C:/a.png','A1',['k'],'k',[])['status'],'already_present')
 def test_upload_ambiguous_input(self):
  f={'type':'attachment','label':'规格图','ref':'n1'}
  with self.assertRaises(ControlError):self.e.upload(f,'C:/a.png','A1',[],'k',[{'ref':'f1'},{'ref':'f2'}])
 def test_material_sum(self):
  with self.assertRaises(ControlError):self.e.material_percent([],[{'name':'wool','percent':99}],'A1')
 def test_material_steps(self):
  p=self.e.material_percent([{'name':'wool','inputs':[{'ref':'p1'}]},{'name':'cotton','inputs':[{'ref':'p2'}]}],[{'name':'wool','percent':40},{'name':'cotton','percent':60}],'A1')
  self.assertEqual([s['args']['text'] for s in p['steps']],['40','60'])
 def test_material_sum_accepts_decimal_precision(self):
  names=['a','b','c'];rows=[{'name':n,'inputs':[{'ref':'p'+str(i)}]} for i,n in enumerate(names)]
  for percents in ([33.3,33.3,33.4],[0.1,0.2,99.7],[0.1,32.3,67.6]):
   parts=[{'name':n,'percent':p} for n,p in zip(names,percents)]
   p=self.e.material_percent(rows,parts,'A1')
   self.assertEqual([s['args']['text'] for s in p['steps']],[str(x) for x in percents])
  rows2=[{'name':'a','inputs':[{'ref':'p1'}]},{'name':'b','inputs':[{'ref':'p2'}]}]
  p=self.e.material_percent(rows2,[{'name':'a','percent':0},{'name':'b','percent':100}],'A1')
  self.assertEqual([s['args']['text'] for s in p['steps']],['0','100'])
 def test_material_rejects_invalid_percent(self):
  rows=[{'name':'wool','inputs':[{'ref':'p1'}]},{'name':'cotton','inputs':[{'ref':'p2'}]}]
  bads=[None,'abc',True,False,'NaN',float('nan'),'Infinity',float('inf'),-1,101]
  for bad in bads:
   with self.assertRaises(ControlError,msg=repr(bad)):
    self.e.material_percent(rows,[{'name':'wool','percent':bad},{'name':'cotton','percent':100}],'A1')
  with self.assertRaises(ControlError):self.e.material_percent(rows,[{'name':'wool'}],'A1')
  with self.assertRaises(ControlError):
   self.e.material_percent(rows,[{'name':'wool','percent':100.5},{'name':'cotton','percent':-0.5}],'A1')
 def test_plan_only_playwright_tools(self):
  from control_engine import STEP_TOOLS
  plans=[self._fill(),self.e.choose(self.field,'a',[{'title':'a','ref':'n1','visible':True,'id':'x'}],True),self.e.open_enum(self.field)]
  for p in plans:
   for s in p['steps']:self.assertIn(s['tool'],STEP_TOOLS)

if __name__=='__main__':unittest.main(verbosity=2)
