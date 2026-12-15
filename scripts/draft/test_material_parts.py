import unittest
from material_parts import split_parts,parse_composition,MaterialError
from draft_guard import plan
from test_draft_guard import packet,fact
from declarative_rules import resolve,seal
M={'1':'主面料','2':'里料'}
RAW='1:50%UP 50%聚酯纤维\n2:100%聚酯纤维'
def rule(**kw):
 d={'id':'parts','key':'material_part_layout','op':'material_parts','part_mapping':M,'source_field':'material_raw','source_ref':'fixture:user-confirmation','scope':'product','scope_value':'fixture-style','state':'active','business_confirmed':True,'interpreter_verified':True};d.update(kw);return seal(d)
def facts():return {'material_raw':{'value':RAW,'source_ref':'fixture:E27','origin':'customer','nature':'real'}}
class Parts(unittest.TestCase):
 def split(self,raw=RAW):return split_parts(raw,M,'fixture:E27','fixture:confirmation')
 def test_main(self):self.assertEqual(self.split()['parts'][0]['part'],'主面料')
 def test_lining(self):self.assertEqual(self.split()['parts'][1]['part'],'里料')
 def test_no_up_alias(self):self.assertEqual(self.split()['parts'][0]['raw_value'],'50%UP 50%聚酯纤维')
 def test_lining_value(self):self.assertEqual(self.split()['parts'][1]['raw_value'],'100%聚酯纤维')
 def test_same_line(self):self.assertEqual(len(self.split('1:50%UP 50%聚酯纤维2:100%聚酯纤维')['parts']),2)
 def test_fullwidth(self):self.assertEqual(self.split('1：50%UP 50%聚酯纤维；2：100%聚酯纤维')['parts'][1]['raw_value'],'100%聚酯纤维')
 def test_source_span(self):
  o=self.split()
  for p in o['parts']:self.assertEqual(RAW[slice(*p['span'])],p['raw_span'])
 def test_reverse_order(self):self.assertEqual(self.split('2:100%涤纶\n1:100%棉')['parts'][0]['part'],'里料')
 def test_no_write(self):self.assertFalse(self.split()['platform_write_allowed'])
 def test_not_identity(self):self.assertFalse(self.split()['material_identity_confirmed'])
 def test_no_evidence(self):
  with self.assertRaises(MaterialError):split_parts(RAW,M,'fixture:E27','')
 def test_no_prefix(self):
  with self.assertRaises(MaterialError):self.split('100%棉')
 def test_duplicate(self):
  with self.assertRaises(MaterialError):self.split('1:50%棉1:50%涤纶2:100%涤纶')
 def test_unknown_number(self):
  with self.assertRaises(MaterialError):self.split('1:棉2:涤纶3:羽绒')
 def test_missing_part(self):
  with self.assertRaises(MaterialError):self.split('1:100%棉')
 def test_empty_part(self):
  with self.assertRaises(MaterialError):self.split('1:2:100%涤纶')
 def test_unassigned_prefix(self):
  with self.assertRaises(MaterialError):self.split('羊皮1:棉2:涤纶')
 def test_decimal_not_numbered(self):
  with self.assertRaises(MaterialError):self.split('1.1:棉2:涤纶')
 def test_resolve_no_executable_fact(self):
  o=resolve([rule()],{'style_key':'fixture-style'},facts());self.assertNotIn('material_part_layout',o['facts']);self.assertFalse(o['settings']['material_part_layout']['platform_write_allowed'])
 def test_scope_not_expand(self):self.assertFalse(resolve([rule()],{'style_key':'other'},facts())['settings'])
 def test_candidate_not_execute(self):self.assertFalse(resolve([rule(state='candidate')],{'style_key':'fixture-style'},facts())['settings'])
 def test_config_change(self):
  r=rule();r['source_ref']='changed';self.assertTrue(resolve([r],{'style_key':'fixture-style'},facts())['gaps'])
 def test_mock_cannot_promote(self):
  f=facts();f['material_raw']['nature']='mock';self.assertFalse(resolve([rule()],{'style_key':'fixture-style'},f)['settings'])
class SourceNames(unittest.TestCase):
 def parse(self,raw='50%UP 50%聚酯纤维'):return parse_composition(raw,'fixture:E27',{'confirmed':True,'source_ref':'fixture:raw-names-policy'})
 def material(self):
  p=packet();p['facts']['fabric']=fact({'主面料':[{'name':'UP','percent':50},{'name':'聚酯纤维','percent':50}]});p['page']['fields'].append({'key':'fabric','type':'material','material_options_complete':True,'material_options':{'主面料':[{'label':'聚酯纤维','id':'polyester'}]},'allow_material_custom':True,'material_custom_entry_source_ref':'fixture:normal-ui'});p['material_source_name_authorization']={'enabled':True,'shop':p['shop'],'source_ref':'fixture:source-name-policy'};return p
 def test_raw_up(self):self.assertEqual(self.parse()['parts'][0]['name'],'UP')
 def test_unknown_abbreviation(self):self.assertEqual(self.parse('100%XYZ')['parts'][0]['name'],'XYZ')
 def test_no_chemical_guess(self):self.assertFalse(self.parse()['chemical_identity_inferred'])
 def test_platform_not_inferred(self):self.assertFalse(self.parse()['platform_write_allowed'])
 def test_decimals(self):self.assertEqual(self.parse('80%羊毛 17.7%聚酯纤维 2.3%亚麻')['parts'][1]['percent'],17.7)
 def test_percent_fullwidth(self):self.assertEqual(self.parse('100％UP')['parts'][0]['name'],'UP')
 def test_sum_bad(self):
  with self.assertRaises(MaterialError):self.parse('50%UP 40%聚酯纤维')
 def test_missing_percent(self):
  with self.assertRaises(MaterialError):self.parse('UP')
 def test_duplicate(self):
  with self.assertRaises(MaterialError):self.parse('50%UP 50%UP')
 def test_no_policy(self):
  with self.assertRaises(MaterialError):parse_composition('100%UP','fixture:E27',{})
 def test_custom_up_action(self):
  o=plan(self.material());self.assertEqual(o['custom_actions'][0]['values'][0]['name'],'UP');self.assertFalse(o['save_attempt_allowed']);self.assertNotIn('fabric',[x['field'] for x in o['allowed_fields']])
 def test_no_custom_without_ui(self):
  p=self.material();p['page']['fields'][-1]['allow_material_custom']=False;self.assertFalse(plan(p)['custom_actions'])
 def test_no_custom_without_policy(self):
  p=self.material();p['material_source_name_authorization']['enabled']=False;self.assertFalse(plan(p)['custom_actions'])
 def test_wrong_shop_no_custom(self):
  p=self.material();p['material_source_name_authorization']['shop']='other';self.assertFalse(plan(p)['custom_actions'])
 def test_incomplete_no_custom(self):
  p=self.material();p['page']['fields'][-1]['material_options_complete']=False;self.assertFalse(plan(p)['custom_actions'])
 def test_ambiguity_no_custom(self):
  p=self.material();p['page']['fields'][-1]['material_options']['主面料'] += [{'label':'UP','id':'a'},{'label':'UP','id':'b'}];self.assertFalse(plan(p)['custom_actions'])
 def test_verified_raw_name_kept(self):
  p=self.material();p['page']['fields'][-1]['material_options_verified']=True;o=plan(p);self.assertEqual(next(x for x in o['allowed_fields'] if x['field']=='fabric')['value']['主面料'][0]['name'],'UP')
 def test_mock_no_custom(self):
  p=self.material();p['facts']['fabric']['nature']='mock';self.assertFalse(plan(p)['custom_actions'])
if __name__=='__main__':unittest.main(verbosity=2)
