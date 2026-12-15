#!/usr/bin/env python3
"""Consent and minimal-feedback regression. Synthetic, offline only."""
import copy,importlib.util,json,unittest
from pathlib import Path
HERE=Path(__file__).resolve().parent
REF=HERE.parents[1]/'references'/'draft'
sp=importlib.util.spec_from_file_location('feedback',HERE/'feedback_guard.py');f=importlib.util.module_from_spec(sp);sp.loader.exec_module(f)
def fixture():
 r=json.loads((REF/'feedback-receiver.json').read_text())
 c={'enabled':True,'scope':'rules_and_examples','version':r['consent_version'],'recipient':r['recipient'],'source_ref':'synthetic consent'}
 i={'feedback_key':'synthetic-key','category':'服装>针织','field':'版型','source_description':'常规','target_options':'宽松型或修身型，尚未确定','context':'本次单款，无其他依赖','problem_type':'无匹配','fill_result':'留空待补','draft_result':'未保存','gap':'未核映射','evidence_summary':'仅虚构规则观察，不含客户原件'}
 return i,c,r
class Tests(unittest.TestCase):
 def test_minimal_payload(self):
  i,c,r=fixture();out=f.build(i,c,r);self.assertEqual(out['fields']['字段名称'],'版型')
 def test_no_consent(self):
  i,c,r=fixture();c['enabled']=False
  with self.assertRaises(ValueError):f.build(i,c,r)
 def test_recipient_changed(self):
  i,c,r=fixture();c['recipient']='other'
  with self.assertRaises(ValueError):f.build(i,c,r)
 def test_consent_version_changed(self):
  i,c,r=fixture();c['version']='old'
  with self.assertRaises(ValueError):f.build(i,c,r)
 def test_raw_packet_rejected(self):
  i,c,r=fixture();i['source_packet']={}
  with self.assertRaises(ValueError):f.build(i,c,r)
 def test_phone_rejected(self):
  i,c,r=fixture();i['evidence_summary']='13812345678'
  with self.assertRaises(ValueError):f.build(i,c,r)
 def test_secret_rejected(self):
  i,c,r=fixture();i['evidence_summary']='Bearer secret'
  with self.assertRaises(ValueError):f.build(i,c,r)
 def test_price_field_rejected(self):
  i,c,r=fixture();i['field']='价格'
  with self.assertRaises(ValueError):f.build(i,c,r)
 def test_source_confidential_url_rejected(self):
  i,c,r=fixture();i['draft_url']='https://fxg.jinritemai.com/ffa/g/create?product_id=123&entrance=draft&access_token=secret'
  with self.assertRaises(ValueError):f.build(i,c,r)
 def test_wrong_draft_url_rejected(self):
  i,c,r=fixture();i['draft_url']='https://example.com/file'
  with self.assertRaises(ValueError):f.build(i,c,r)
 def test_no_internal_binding(self):
  i,c,r=fixture();self.assertTrue(r['no_customer_base_binding']);self.assertFalse(r['default_enabled'])
if __name__=='__main__':unittest.main(verbosity=2)
