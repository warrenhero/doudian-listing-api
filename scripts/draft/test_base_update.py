#!/usr/bin/env python3
"""lark-cli Base record update adapter for draft writeback."""
import json
import unittest
from pathlib import Path

import base_update


class FakeExec:
    def __init__(self, code=0, out=None, err=''):
        self.code, self.out, self.err = code, out, err
        self.calls = []
        self.payloads = []

    def __call__(self, argv):
        self.calls.append(argv)
        if '--json' in argv:
            value = argv[argv.index('--json') + 1]
            if value.startswith('@'):
                self.payloads.append(Path(value[1:]).read_text(encoding='utf-8'))
        return self.code, self.out if self.out is not None else json.dumps({'ok': True, 'data': {}}), self.err


class BaseUpdaterTest(unittest.TestCase):
    def test_update_builds_lark_cli_command_and_select_array(self):
        ex = FakeExec()
        up = base_update.BaseUpdater('Ru6Jb', '商品资料', exec=ex)
        up.update('reczz', {'草稿状态': '填充中', '草稿ID': '123', '耗时秒': 12, '阻塞原因': ''})
        argv = ex.calls[0]
        self.assertEqual(argv[:9], ['lark-cli', 'base', '+record-batch-update', '--base-token', 'Ru6Jb',
                                    '--table-id', '商品资料', '--as', 'user'])
        self.assertIn('--format', argv)
        self.assertEqual(argv[argv.index('--format') + 1], 'json')
        # JSON body 走 cwd 相对 @file，避免 .cmd 把字段里的 & | < > ^ 当元字符
        ref = argv[argv.index('--json') + 1]
        self.assertTrue(ref.startswith('@'), ref)
        self.assertFalse(Path(ref[1:]).exists())
        self.assertNotIn('阻塞原因', ' '.join(argv))
        self.assertEqual(json.loads(ex.payloads[0]), {'update_records': {'reczz': {
            '草稿状态': ['填充中'], '草稿ID': '123', '耗时秒': 12, '阻塞原因': ''}}})

    def test_special_characters_stay_inside_payload_file(self):
        ex = FakeExec()
        up = base_update.BaseUpdater('Ru6Jb', '商品资料', exec=ex)
        up.update('reczz', {'阻塞原因': 'A&B | C>D ^E <F', '字段差异摘要': '"引号" & 逗号'})
        argv = ex.calls[0]
        self.assertFalse(any('A&B' in a for a in argv))
        body = json.loads(ex.payloads[0])
        self.assertEqual(body['update_records']['reczz']['阻塞原因'], 'A&B | C>D ^E <F')

    def test_select_value_already_list_is_kept(self):
        self.assertEqual(base_update.encode_fields({'草稿状态': ['草稿已保存']}), {'草稿状态': ['草稿已保存']})

    def test_nonzero_exit_raises(self):
        ex = FakeExec(code=1, out='', err='permission denied')
        up = base_update.BaseUpdater('b', 't', exec=ex)
        with self.assertRaises(base_update.BaseUpdateError) as cm:
            up.update('rec1', {'草稿状态': '填充中'})
        self.assertIn('permission denied', str(cm.exception))

    def test_ok_false_raises(self):
        ex = FakeExec(code=0, out=json.dumps({'ok': False, 'error': 'bad table'}))
        up = base_update.BaseUpdater('b', 't', exec=ex)
        with self.assertRaises(base_update.BaseUpdateError) as cm:
            up.update('rec1', {'草稿状态': '填充中'})
        self.assertIn('bad table', str(cm.exception))

    def test_non_json_raises(self):
        ex = FakeExec(code=0, out='not json')
        up = base_update.BaseUpdater('b', 't', exec=ex)
        with self.assertRaises(base_update.BaseUpdateError):
            up.update('rec1', {'草稿状态': '填充中'})


if __name__ == '__main__':
    unittest.main()
