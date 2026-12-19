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

    def test_begin_refused_when_draft_id_present_regardless_of_state(self):
        for s in ('阻塞', '草稿已保存', '未开始', None):
            self.refused(prod(s, 'D123'))

    def test_begin_update_does_not_auto_replay_existing_draft(self):
        for s in ('草稿已保存', '阻塞', '未开始'):
            rec = Recorder()
            with self.assertRaises(bw.AlreadyFilled):
                bw.begin_update(prod(s, 'D123'), rec)
            self.assertEqual(rec.calls, [])

    def test_begin_update_without_draft_id_behaves_like_begin_fill(self):
        rec = Recorder()
        bw.begin_update(prod('阻塞'), rec)
        self.assertEqual(rec.calls, [('p1', {'草稿状态': '填充中', '阻塞原因': '', '字段差异摘要': ''})])

    def test_begin_update_still_refuses_unknown_and_filling(self):
        for s in ('未知', '填充中'):
            rec = Recorder()
            with self.assertRaises(bw.AlreadyFilled):
                bw.begin_update(prod(s, 'D123'), rec)
            self.assertEqual(rec.calls, [])

    def test_finish_writes_id_and_state(self):
        rec = Recorder()
        bw.finish_saved('p1', 'D9', '无差异', 12.5, rec)
        self.assertEqual(rec.calls, [('p1', {'草稿状态': '草稿已保存', '草稿ID': 'D9',
                                             '字段差异摘要': '无差异', '耗时秒': 12.5, '阻塞原因': ''})])

    def test_blocked_draft_with_id_still_refused(self):
        # 已有草稿ID一律阻塞、不自动重放；需人工在后台处理后才能在无草稿ID时重跑
        rec = Recorder()
        with self.assertRaises(bw.AlreadyFilled):
            bw.begin_fill(prod('阻塞', 'D1'), rec)
        self.assertEqual(rec.calls, [])

    def test_blocked_without_draft_id_can_start_fill(self):
        rec = Recorder()
        bw.begin_fill(prod('阻塞'), rec)
        self.assertEqual(rec.calls, [('p1', {'草稿状态': '填充中', '阻塞原因': '', '字段差异摘要': ''})])

    def test_finish_result_saved_only_when_clean(self):
        rec = Recorder()
        bw.finish_result('p1', 'D9', '无差异', 3.0, [], rec)
        self.assertEqual(rec.calls, [('p1', {'草稿状态': '草稿已保存', '草稿ID': 'D9',
                                             '字段差异摘要': '无差异', '耗时秒': 3.0, '阻塞原因': ''})])

    def test_finish_result_blocks_on_failed_field(self):
        rec = Recorder()
        bw.finish_result('p1', 'D9', '无差异', 3.0, [{'field': '颜色分类', 'error': '级联失败'}], rec)
        (rid, fields), = rec.calls
        self.assertEqual(fields['草稿状态'], '阻塞')
        self.assertEqual(fields['草稿ID'], 'D9')
        self.assertEqual(fields['字段差异摘要'], '无差异')
        self.assertIn('颜色分类', fields['阻塞原因'])

    def test_finish_result_blocks_with_empty_diff_summary(self):
        rec = Recorder()
        bw.finish_result('p1', 'D9', '', 3.0, [{'field': '颜色分类', 'error': '级联失败'}], rec)
        (rid, fields), = rec.calls
        self.assertEqual(fields['字段差异摘要'], '')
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
        self.assertEqual(rec.calls, [('p1', {'草稿状态': '阻塞', '阻塞原因': '类目缺失', '字段差异摘要': ''}),
                                      ('p1', {'草稿状态': '未知'})])

    def test_success_blocked_success_transition_clears_stale_fields(self):
        rec = Recorder()
        bw.finish_saved('p1', 'D1', '差异A', 1, rec)
        bw.mark_blocked('p1', '旧阻塞', rec)
        bw.finish_saved('p1', 'D2', '无差异', 2, rec)
        first_saved, blocked, final_saved = (fields for _, fields in rec.calls)
        self.assertEqual(first_saved['阻塞原因'], '')
        self.assertEqual(blocked['阻塞原因'], '旧阻塞')
        self.assertEqual(blocked['字段差异摘要'], '')
        self.assertEqual(final_saved['阻塞原因'], '')
        self.assertEqual(final_saved['字段差异摘要'], '无差异')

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
