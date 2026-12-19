#!/usr/bin/env python3
import tempfile,unittest
from pathlib import Path
from unittest.mock import patch
import run_timing as r
class Tests(unittest.TestCase):
 def test_order_wall_nonoverlap(self):
  with tempfile.TemporaryDirectory() as d:
   t=r.Timer(Path(d)/'t.jsonl');n=iter(range(100,110))
   with patch.object(r,'now',side_effect=lambda: {'epoch':next(n),'monotonic':0,'iso':'test'}):
    t.start();t.stage('source')
    with t.span('read',kind='offline'):pass
    t.stage('preflight');t.finish('blocked')
   o=t.report();self.assertEqual(o['wall_seconds'],5);self.assertEqual(o['stages'][0]['wall_seconds'],3);self.assertEqual(o['stages'][0]['instrumented_seconds'],1)
 def test_no_overwrite(self):
  with tempfile.TemporaryDirectory() as d:
   t=r.Timer(Path(d)/'x');t.start()
   with self.assertRaises(ValueError):t.start()
 def test_error_span_closed(self):
  with tempfile.TemporaryDirectory() as d:
   t=r.Timer(Path(d)/'x');t.start();t.stage('media')
   with self.assertRaises(ValueError):
    with t.span('retry',retry=True):raise ValueError('fixture')
   t.finish('blocked');o=t.report();self.assertFalse(o['unclosed_spans']);self.assertEqual(o['stages'][0]['error_spans'],1)
 def test_zero_length_error_span_still_counted(self):
  with tempfile.TemporaryDirectory() as d:
   t=r.Timer(Path(d)/'x')
   n=iter([99,100,101,101,102])
   with patch.object(r,'now',side_effect=lambda: {'epoch':next(n),'monotonic':0,'iso':'test'}):
    t.start();t.stage('media')
    with self.assertRaises(ValueError):
     with t.span('retry',retry=True,operations=2):raise ValueError('fixture')
    t.finish('blocked')
   st=t.report()['stages'][0];self.assertEqual((st['tool_spans'],st['error_spans'],st['retry_spans'],st['declared_operations']),(1,1,1,2))
 def test_unknown_stage(self):
  with tempfile.TemporaryDirectory() as d:
   with self.assertRaises(ValueError):r.Timer(Path(d)/'x').stage('invalid')
 def test_start_to_first_stage_and_single_visit(self):
  with tempfile.TemporaryDirectory() as d:
   t=r.Timer(Path(d)/'t.jsonl');n=iter([100,103,110])
   with patch.object(r,'now',side_effect=lambda: {'epoch':next(n),'monotonic':0,'iso':'test'}):
    t.start();t.stage('source');t.finish('ok')
   o=t.report()
   self.assertEqual(o['start_to_first_stage_seconds'],3)
   self.assertEqual(o['stages'][0]['visits'],1)
 def test_no_stage_start_interval_is_none(self):
  with tempfile.TemporaryDirectory() as d:
   t=r.Timer(Path(d)/'t.jsonl');n=iter([100,105])
   with patch.object(r,'now',side_effect=lambda: {'epoch':next(n),'monotonic':0,'iso':'test'}):
    t.start();t.finish('ok')
   o=t.report()
   self.assertEqual(o['stages'],[])
   self.assertIsNone(o['start_to_first_stage_seconds'])
 def test_revisit_same_stage_merges_and_accumulates(self):
  with tempfile.TemporaryDirectory() as d:
   t=r.Timer(Path(d)/'t.jsonl');n=iter([100,110,112,115,120,130,132,134,135,136,140])
   with patch.object(r,'now',side_effect=lambda: {'epoch':next(n),'monotonic':0,'iso':'test'}):
    t.start();t.stage('attributes')
    with t.span('read',kind='offline',operations=2):pass
    t.stage('media');t.stage('attributes')
    with t.span('wait',kind='explicit_wait'):pass
    with self.assertRaises(ValueError):
     with t.span('retry',retry=True,operations=3):raise ValueError('fixture')
    t.finish('blocked')
   o=t.report()
   self.assertEqual([s['stage'] for s in o['stages']],['attributes','media'])
   a=o['stages'][0]
   self.assertEqual(a['visits'],2)
   self.assertEqual((a['wall_seconds'],a['instrumented_seconds'],a['explicit_wait_seconds'],a['intercall_unclassified_seconds']),(20,4,2,14))
   self.assertEqual((a['tool_spans'],a['declared_operations'],a['retry_spans'],a['error_spans']),(3,5,1,1))
   m=o['stages'][1]
   self.assertEqual((m['visits'],m['wall_seconds'],m['tool_spans']),(1,10,0))
   self.assertEqual(o['start_to_first_stage_seconds'],10)
if __name__=='__main__':unittest.main()
