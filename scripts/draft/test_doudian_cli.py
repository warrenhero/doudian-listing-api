#!/usr/bin/env python3
"""Official doudian-open-cli wrapper: JSON in/out, errors as CliError, temp payload files."""
import unittest

import doudian_cli


def exec_returning(code, out, err='', captured=None):
    def run(argv):
        if captured is not None:
            captured.append(argv)
        return code, out, err
    return run


class FakeExec:
    def __init__(self, code, out, err=''):
        self.code, self.out, self.err = code, out, err
        self.calls = []
        self.seen_data = []

    def __call__(self, argv):
        self.calls.append(list(argv))
        if '--data' in argv:
            path = argv[argv.index('--data') + 1]
            if path.startswith('@'):
                with open(path[1:], encoding='utf-8') as f:
                    self.seen_data.append(f.read())
        return self.code, self.out, self.err


class ApiTest(unittest.TestCase):
    def test_success_uses_temp_file_and_returns_data(self):
        ex = FakeExec(0, '{"ok":true,"dry_run":false,"data":{"product_id":"3860049392476226009"}}')
        cli = doudian_cli.DoudianCli(exec=ex)
        data = cli.api('POST', '/product/addV2', {'name': '测试', 'commit': False})
        self.assertEqual(data, {'product_id': '3860049392476226009'})
        argv = ex.calls[0]
        self.assertEqual(argv[:5], ['doudian-open-cli', 'api', 'POST', '--path', '/product/addV2'])
        self.assertIn('--output', argv)
        self.assertEqual(argv[argv.index('--output') + 1], 'json')
        payload_arg = argv[argv.index('--data') + 1]
        self.assertTrue(payload_arg.startswith('@'))
        # temp payload file is removed after the call
        self.assertFalse(doudian_cli.Path(payload_arg[1:]).exists())
        self.assertEqual(doudian_cli.json.loads(ex.seen_data[0]), {'name': '测试', 'commit': False})

    def test_dry_run_flag_is_forwarded(self):
        ex = FakeExec(0, '{"ok":true,"dry_run":true,"request":{"path":"/product/addV2"}}')
        cli = doudian_cli.DoudianCli(exec=ex)
        out = cli.api('POST', '/product/addV2', {'name': 'x'}, dry_run=True)
        self.assertIn('--dry-run', ex.calls[0])
        self.assertTrue(out['dry_run'])

    def test_api_error_is_structured(self):
        err = ('{"type":"api","code":"isv.app-permissions-insufficient","message":"应用无权限调用该接口，请先申请接口权限包",'
               '"log_id":"log1","body":{"code":30001,"sub_code":"isv.app-permissions-insufficient","sub_msg":"应用无权限调用该接口"}}')
        cli = doudian_cli.DoudianCli(exec=FakeExec(1, '', err))
        with self.assertRaises(doudian_cli.CliError) as cm:
            cli.api('POST', '/product/addV2', {})
        exc = cm.exception
        self.assertEqual(exc.code, 'isv.app-permissions-insufficient')
        self.assertTrue(exc.is_permission_denied)
        self.assertIn('应用无权限', str(exc))
        self.assertEqual(exc.exit_code, 1)

    def test_non_json_error_keeps_raw_text(self):
        cli = doudian_cli.DoudianCli(exec=FakeExec(4, '', 'network unreachable'))
        with self.assertRaises(doudian_cli.CliError) as cm:
            cli.api('GET', '/product/detail', {'product_id': '1'})
        self.assertEqual(cm.exception.exit_code, 4)
        self.assertIn('network unreachable', str(cm.exception))

    def test_ok_false_is_error(self):
        cli = doudian_cli.DoudianCli(exec=FakeExec(0, '{"ok":false,"message":"bad"}', ''))
        with self.assertRaises(doudian_cli.CliError):
            cli.api('GET', '/product/detail', {})

    def test_exit0_non_json_and_ok_false_keep_exit_code_for_callers(self):
        cli = doudian_cli.DoudianCli(exec=FakeExec(0, 'not json at all', ''))
        with self.assertRaises(doudian_cli.CliError) as cm:
            cli.api('POST', '/product/addV2', {})
        self.assertEqual(cm.exception.exit_code, 0)
        self.assertEqual(cm.exception.code, None)
        cli = doudian_cli.DoudianCli(exec=FakeExec(0, '{"ok":false,"code":"isv.app-permissions-insufficient","message":"bad"}', ''))
        with self.assertRaises(doudian_cli.CliError) as cm:
            cli.api('POST', '/product/addV2', {})
        self.assertEqual(cm.exception.exit_code, 0)
        self.assertEqual(cm.exception.code, 'isv.app-permissions-insufficient')

    def test_auth_status_and_version(self):
        ex = FakeExec(0, '{"ok":true,"identity":{"kind":"authorized","expires_at":"2026-12-24T14:18:11Z"}}', '')
        cli = doudian_cli.DoudianCli(exec=ex)
        st = cli.auth_status()
        self.assertEqual(st['identity']['kind'], 'authorized')
        self.assertEqual(ex.calls[0][:3], ['doudian-open-cli', 'auth', 'status'])
        self.assertIn('--output', ex.calls[0])


    def test_init_generic_passes_credentials_as_flags(self):
        ex = FakeExec(0, '{"ok":true,"identity":{"kind":"generic","app_key":"7719000011112222333"}}')
        cli = doudian_cli.DoudianCli(exec=ex)
        out = cli.init_generic('K1', 'S2', 'T3')
        self.assertEqual(out['identity']['kind'], 'generic')
        self.assertEqual(ex.calls[0], ['doudian-open-cli', 'init', '--kind', 'generic', '--app-key', 'K1',
                                       '--app-secret', 'S2', '--access-token', 'T3', '--output', 'json'])

    def test_init_generic_rejects_shell_metacharacters_before_spawning(self):
        ex = FakeExec(0, '{"ok":true}')
        cli = doudian_cli.DoudianCli(exec=ex)
        for bad in ('a&b', 'a|b', 'a b', 'a"b', "a'b", 'a^b', 'a>b', 'a<b', 'a%b', 'a\nb', 'a\tb', 'a(b'):
            with self.assertRaises(doudian_cli.CliError):
                cli.init_generic('K1', bad, 'T3')
        self.assertEqual(ex.calls, [])

    def test_init_generic_accepts_token_charset(self):
        ex = FakeExec(0, '{"ok":true}')
        cli = doudian_cli.DoudianCli(exec=ex)
        cli.init_generic('7719000011112222333', 's3cr3t_Key-1.a', 'tok+en/val=ue-1_2.3')
        self.assertEqual(len(ex.calls), 1)

    def test_init_generic_error_and_logout(self):
        err = '{"type":"auth","message":"local credential exists"}'
        cli = doudian_cli.DoudianCli(exec=FakeExec(3, '', err))
        with self.assertRaises(doudian_cli.CliError) as cm:
            cli.init_generic('K', 'S', 'T')
        self.assertEqual(cm.exception.exit_code, 3)
        ex = FakeExec(0, '{"ok":true,"data":{"authenticated":false}}')
        self.assertFalse(doudian_cli.DoudianCli(exec=ex).logout()['data']['authenticated'])
        self.assertEqual(ex.calls[0], ['doudian-open-cli', 'auth', 'logout', '--output', 'json'])


if __name__ == '__main__':
    unittest.main()
