#!/usr/bin/env python3
"""Synthetic tests for base_writeback. update is injected; no Lark access."""
import importlib.util, unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent


def _load(name):
    spec = importlib.util.spec_from_file_location(name, HERE / (name + '.py'))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


bw = _load('base_writeback')
ALLOWED = {'草稿状态', '草稿ID', '字段差异摘要', '耗时秒', '阻塞原因'}


def prod(state='未开始', draft_id=None):
    return {'record_id': 'p1', '草稿状态': [state] if state else None, '草稿ID': draft_id}


class Recorder:
    def __init__(self):
        self.calls = []

    def __call__(self, rid, fields):
        self.calls.append((rid, dict(fields)))


class Tests(unittest.TestCase):
    def refused(self, p):
        rec = Recorder()
        with self.assertRaises(bw.AlreadyFilled) as cm:
            bw.begin_fill(p, rec)
        self.assertEqual(rec.calls, [])
        return str(cm.exception)

    def test_begin_refused_when_draft_id_present(self):
        self.refused(prod('未开始', 'D123'))

    def test_begin_refused_when_saved(self):
        self.refused(prod('草稿已保存'))

    def test_begin_refused_when_unknown(self):
        self.assertIn('只读恢复', self.refused(prod('未知')))

    def test_begin_refused_when_filling(self):
        self.refused(prod('填充中'))

    def test_begin_allowed_when_blocked_or_not_started(self):
        for s in ('阻塞', '未开始', None):
            rec = Recorder()
            bw.begin_fill(prod(s), rec)
            self.assertEqual(rec.calls, [('p1', {'草稿状态': '填充中'})])

    def test_begin_update_allows_existing_draft(self):
        for s in ('草稿已保存', '阻塞', '未开始'):
            rec = Recorder()
            bw.begin_update(prod(s, 'D123'), rec)
            self.assertEqual(rec.calls, [('p1', {'草稿状态': '填充中'})])

    def test_begin_update_still_refuses_unknown_and_filling(self):
        for s in ('未知', '填充中'):
            rec = Recorder()
            with self.assertRaises(bw.AlreadyFilled):
                bw.begin_update(prod(s, 'D123'), rec)
            self.assertEqual(rec.calls, [])

    def test_finish_writes_id_and_state(self):
        rec = Recorder()
        bw.finish_saved('p1', 'D9', '无差异', 12.5, rec)
        self.assertEqual(rec.calls, [('p1', {'草稿状态': '草稿已保存', '草稿ID': 'D9', '字段差异摘要': '无差异', '耗时秒': 12.5})])

    def test_blocked_draft_with_id_can_be_refilled(self):
        # 上一轮保存了草稿但有未闭合项（阻塞）：批量重扫时应能在同一草稿上继续，而不是被「已有草稿ID」挡住
        rec = Recorder()
        bw.begin_fill(prod('阻塞', 'D1'), rec)
        self.assertEqual(rec.calls, [('p1', {'草稿状态': '填充中'})])

    def test_finish_result_saved_only_when_clean(self):
        rec = Recorder()
        bw.finish_result('p1', 'D9', '无差异', 3.0, [], rec)
        self.assertEqual(rec.calls, [('p1', {'草稿状态': '草稿已保存', '草稿ID': 'D9', '字段差异摘要': '无差异', '耗时秒': 3.0})])

    def test_finish_result_blocks_on_failed_field(self):
        rec = Recorder()
        bw.finish_result('p1', 'D9', '无差异', 3.0, [{'field': '颜色分类', 'error': '级联失败'}], rec)
        (rid, fields), = rec.calls
        self.assertEqual(fields['草稿状态'], '阻塞')
        self.assertEqual(fields['草稿ID'], 'D9')
        self.assertIn('颜色分类', fields['阻塞原因'])

    def test_finish_result_blocks_on_diff(self):
        rec = Recorder()
        bw.finish_result('p1', 'D9', '规格顺序', 3.0, [], rec)
        (rid, fields), = rec.calls
        self.assertEqual(fields['草稿状态'], '阻塞')
        self.assertIn('规格顺序', fields['阻塞原因'])

    def test_blocked_and_unknown(self):
        rec = Recorder()
        bw.mark_blocked('p1', '类目缺失', rec)
        bw.mark_unknown('p1', rec)
        self.assertEqual(rec.calls, [('p1', {'草稿状态': '阻塞', '阻塞原因': '类目缺失'}), ('p1', {'草稿状态': '未知'})])

    def test_only_allowed_fields_written(self):
        rec = Recorder()
        bw.begin_fill(prod(), rec)
        bw.finish_saved('p1', 'D', 's', 1, rec)
        bw.mark_blocked('p1', 'r', rec)
        bw.mark_unknown('p1', rec)
        keys = set().union(*(set(f) for _, f in rec.calls))
        self.assertTrue(keys <= ALLOWED, keys)


if __name__ == '__main__':
    unittest.main()
