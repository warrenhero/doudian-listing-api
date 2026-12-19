#!/usr/bin/env python3
"""base_gateway：lark-cli 读取 Base 的编码、.cmd 解析、超时与错误包装。"""
import json
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

import base_gateway


class Done:
    def __init__(self, code=0, out='', err=''):
        self.returncode, self.stdout, self.stderr = code, out, err


OK_PAGE = {'ok': True, 'data': {'record_id_list': ['r1'], 'data': [['x']], 'fields': ['列'],
                                'field_id_list': ['f1'], 'has_more': False}}


class RealSubprocessTest(unittest.TestCase):
    def test_default_run_decodes_utf8_output(self):
        # 子进程直接写 UTF-8 字节；windows 默认 cp936 解码会失败或乱码
        code = 'import sys; sys.stdout.buffer.write("中文结果".encode("utf-8"))'
        p = base_gateway._default_run([sys.executable, '-c', code])
        self.assertEqual(p.stdout, '中文结果')

    def test_default_run_uses_which_for_exe(self):
        with mock.patch('base_gateway.shutil.which', return_value=r'C:\tools\lark-cli.cmd') as which, \
                mock.patch('base_gateway.subprocess.run', return_value=Done(out='{}')) as run:
            base_gateway._default_run(['lark-cli', 'base', '+record-list'])
        which.assert_called_once_with('lark-cli')
        argv = run.call_args[0][0]
        self.assertEqual(argv[0], r'C:\tools\lark-cli.cmd')
        self.assertEqual(run.call_args[1].get('encoding'), 'utf-8')
        self.assertTrue(run.call_args[1].get('timeout'))

    def test_default_run_wraps_oserror_and_timeout(self):
        with mock.patch('base_gateway.subprocess.run', side_effect=FileNotFoundError('missing')):
            with self.assertRaises(base_gateway.BaseError):
                base_gateway._default_run(['lark-cli'])
        with mock.patch('base_gateway.subprocess.run',
                        side_effect=subprocess.TimeoutExpired(['lark-cli'], 60)):
            with self.assertRaises(base_gateway.BaseError):
                base_gateway._default_run(['lark-cli'])


class ReadRowsTest(unittest.TestCase):
    def test_reads_rows_and_strips_duplicate_display_names(self):
        page = {'ok': True, 'data': {'record_id_list': ['r1'], 'data': [['a', 'b', 'c']],
                                     'fields': ['同名', '同名', '唯一'], 'field_id_list': ['f1', 'f2', 'f3'],
                                     'has_more': False}}
        code, out, err = 0, json.dumps(page, ensure_ascii=False), ''
        rows = base_gateway.read_rows('bas', '表', exec=lambda argv: Done(code, out, err))
        self.assertEqual(rows, [{'f1': 'a', 'f2': 'b', '唯一': 'c', 'record_id': 'r1'}])

    def test_bad_json_is_base_error(self):
        with self.assertRaises(base_gateway.BaseError):
            base_gateway.read_rows('bas', '表', exec=lambda argv: Done(0, 'not json', ''))

    def test_nonzero_exit_is_base_error(self):
        with self.assertRaises(base_gateway.BaseError):
            base_gateway.read_rows('bas', '表', exec=lambda argv: Done(1, '', 'denied'))


class StateFileHelpersTest(unittest.TestCase):
    def test_exclusive_file_lock_is_reentrant(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'state.json'
            with base_gateway.exclusive_file_lock(path, timeout=1):
                with base_gateway.exclusive_file_lock(path, timeout=1):
                    path.write_text('inside-nested-lock', encoding='utf-8')
            self.assertEqual(path.read_text(encoding='utf-8'), 'inside-nested-lock')

    def test_exclusive_file_lock_times_out_with_clear_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'state.json'
            held = threading.Event()
            release = threading.Event()

            def holder():
                with base_gateway.exclusive_file_lock(path, timeout=1):
                    held.set()
                    release.wait(timeout=5)

            thread = threading.Thread(target=holder, daemon=True)
            thread.start()
            self.assertTrue(held.wait(timeout=5))
            try:
                with self.assertRaises(base_gateway.LockTimeout) as cm:
                    with base_gateway.exclusive_file_lock(path, timeout=0.1):
                        pass
                self.assertIn('锁', str(cm.exception))
            finally:
                release.set()
                thread.join(timeout=5)

    def test_atomic_write_text_keeps_old_file_and_cleans_temp_on_failure(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'state.json'
            path.write_text('old-content', encoding='utf-8')
            with mock.patch.object(base_gateway.os, 'replace', side_effect=OSError('disk full')):
                with self.assertRaises(OSError):
                    base_gateway.atomic_write_text(path, 'new-content')
            self.assertEqual(path.read_text(encoding='utf-8'), 'old-content')
            self.assertEqual([p.name for p in Path(tmp).iterdir() if p.name.endswith('.tmp')], [])


if __name__ == '__main__':
    unittest.main()
