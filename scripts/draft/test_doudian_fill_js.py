#!/usr/bin/env python3
"""Regression guards for dynamic selector/RegExp escaping in doudian_fill.js."""
import shutil
import subprocess
import unittest
from pathlib import Path

import fill_plan

JS_PATH = Path(fill_plan.__file__).resolve().with_name('doudian_fill.js')


class EscapeHelpersTest(unittest.TestCase):
    def setUp(self):
        self.src = JS_PATH.read_text(encoding='utf-8')

    def test_dynamic_regex_and_attribute_selectors_use_helpers(self):
        self.assertIn('const escRe =', self.src)
        self.assertIn('const escCss =', self.src)
        for raw in (
            '[title="${value}"]',
            '[title="${group}"]',
            '[title="${color}"]',
            '[attr-field-id="${label}"]',
            '.auto-dropdown-id-${label}',
            'new RegExp(`^${openWith}$`)',
            'new RegExp(`^${color}$`)',
            'new RegExp(`^${size}$`)',
        ):
            self.assertNotIn(raw, self.src)
        for used in ('escRe(openWith)', 'escRe(color)', 'escRe(size)', 'escCss(value)', 'escCss(group)', 'escCss(color)', 'escCss(label)'):
            self.assertIn(used, self.src)

    @unittest.skipUnless(shutil.which('node'), '需要 node 执行 JS helper 测试')
    def test_helpers_escape_regex_and_css_strings_in_node(self):
        lines = [line.strip() for line in self.src.splitlines()
                 if line.strip().startswith(('const escRe =', 'const escCss ='))]
        self.assertEqual(len(lines), 2)
        script = '\n'.join(lines) + r"""
const assert = require('node:assert');
assert.strictEqual(new RegExp(`^${escRe('S(M)')}$`).test('S(M)'), true);
assert.strictEqual(new RegExp(`^${escRe('S(M)')}$`).test('SM'), false);
assert.strictEqual(new RegExp(`^${escRe('a|b')}$`).test('a|b'), true);
assert.strictEqual(new RegExp(`^${escRe('a.b')}$`).test('axb'), false);
assert.strictEqual(escRe('.*+?^${}()|[]\\'), '\\.\\*\\+\\?\\^\\$\\{\\}\\(\\)\\|\\[\\]\\\\');
assert.strictEqual(escCss('a"b\\c'), 'a\\"b\\\\c');
console.log('ok');
"""
        res = subprocess.run(['node', '-e', script], capture_output=True, text=True, check=False)
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(res.stdout.strip(), 'ok')

    @unittest.skipUnless(shutil.which('node'), '需要 node 检查渲染脚本语法')
    def test_rendered_script_parses_in_node(self):
        code = fill_plan.render({'job_version': 2}, 'fill', 'x')
        script = 'const fs=require("fs");new Function("return (" + fs.readFileSync(0,"utf8") + ")");'
        res = subprocess.run(['node', '-e', script], input=code, capture_output=True, text=True, check=False)
        self.assertEqual(res.returncode, 0, res.stderr)


if __name__ == '__main__':
    unittest.main()
