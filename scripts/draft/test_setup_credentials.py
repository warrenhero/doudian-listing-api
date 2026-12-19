#!/usr/bin/env python3
"""Local credential setup wizard: validation, redaction, CLI init flow, local HTTP guard."""
import contextlib
import http.client
import io
import json
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from unittest import mock

import doudian_cli
import setup_credentials as sc
from doudian_cli import CliError


class FakeCli:
    def __init__(self, init_error=None, smoke_error=None, auth_error=None, logout_error=None):
        self.authenticated = False
        self.identity = None
        self.init_error = init_error
        self.smoke_error = smoke_error
        self.auth_error = auth_error
        self.logout_error = logout_error
        self.calls = []

    def auth_status(self):
        self.calls.append(('auth_status',))
        if self.auth_error:
            raise self.auth_error
        out = {'ok': True, 'data': {'authenticated': self.authenticated}}
        if self.authenticated:
            out['identity'] = self.identity
        return out

    def init_generic(self, app_key, app_secret, access_token):
        self.calls.append(('init_generic', app_key, app_secret, access_token))
        if self.init_error:
            raise self.init_error
        self.authenticated = True
        self.identity = {'kind': 'generic', 'app_key': app_key, 'expires_at': '2027-01-01T00:00:00Z'}
        return {'ok': True}

    def logout(self):
        self.calls.append(('logout',))
        if self.logout_error:
            raise self.logout_error
        self.authenticated = False
        self.identity = None
        return {'ok': True}

    def api(self, method, path, data=None, *, dry_run=False):
        self.calls.append(('api', method, path))
        if self.smoke_error:
            raise self.smoke_error
        return {'ok': True}


CREDS = {'app_key': '1234567890123456789', 'app_secret': 'SECRET_ABC', 'access_token': 'TOKEN_XYZ'}


def req(url, payload=None, headers=None):
    data = json.dumps(payload).encode('utf-8') if payload is not None else None
    hdrs = {'Content-Type': 'application/json'}
    hdrs.update(headers or {})
    request = urllib.request.Request(url, data=data, headers=hdrs)
    try:
        with urllib.request.urlopen(request, timeout=5) as r:
            return r.status, r.read().decode('utf-8')
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode('utf-8')


class HelpersTest(unittest.TestCase):
    def test_mask_and_redact(self):
        self.assertEqual(sc.mask_key('1234567890123456789'), '1234****6789')
        self.assertEqual(sc.mask_key('abc'), '***')
        self.assertEqual(sc.mask_key(''), '')
        text = sc.redact('fail SECRET_ABC and TOKEN_XYZ and SECRET_ABC', ['SECRET_ABC', 'TOKEN_XYZ'])
        self.assertNotIn('SECRET_ABC', text)
        self.assertNotIn('TOKEN_XYZ', text)
        self.assertEqual(text, 'fail *** and *** and ***')

    def test_validate_credentials(self):
        self.assertEqual(sc.validate_credentials({'app_key': ' K ', 'app_secret': 'S', 'access_token': 'T'}),
                         {'app_key': 'K', 'app_secret': 'S', 'access_token': 'T'})
        for field in ('app_key', 'app_secret', 'access_token'):
            bad = dict(CREDS, **{field: '   '})
            with self.assertRaises(sc.CredentialError):
                sc.validate_credentials(bad)
        with self.assertRaises(sc.CredentialError):
            sc.validate_credentials([])

    def test_auth_summary(self):
        s = sc.auth_summary({'ok': True, 'data': {'authenticated': True},
                             'identity': {'kind': 'generic', 'app_key': '1234567890123', 'expires_at': 'x'}})
        self.assertTrue(s['authenticated'])
        self.assertEqual(s['kind'], 'generic')
        self.assertEqual(s['app_key_masked'], '1234****0123')
        self.assertFalse(sc.auth_summary({'ok': True, 'data': {'authenticated': False}})['authenticated'])
        expired = sc.auth_summary({'ok': True, 'data': {'authenticated': True},
                                   'identity': {'kind': 'authorized', 'app_key': '1234567890123',
                                                'expires_at': '2020-01-01T00:00:00Z'}})
        self.assertFalse(expired['authenticated'])
        self.assertIsNone(expired['kind'])
        self.assertEqual(expired['app_key_masked'], '')
        future = sc.auth_summary({'ok': True,
                                  'identity': {'kind': 'authorized', 'app_key': '1234567890123',
                                               'expires_at': '2099-01-01T00:00:00Z'}})
        self.assertTrue(future['authenticated'])


class ServiceTest(unittest.TestCase):
    def test_save_success_calls_cli_and_redacts_output(self):
        cli = FakeCli()
        res = sc.CredentialService(cli).save(CREDS)
        self.assertTrue(res['ok'])
        self.assertTrue(res['verified'])
        self.assertEqual(res['kind'], 'generic')
        self.assertEqual(res['app_key_masked'], '1234****6789')
        self.assertIn(('init_generic', '1234567890123456789', 'SECRET_ABC', 'TOKEN_XYZ'), cli.calls)
        self.assertIn(('api', 'GET', '/product/listV2'), cli.calls)
        text = json.dumps(res, ensure_ascii=False)
        self.assertNotIn('SECRET_ABC', text)
        self.assertNotIn('TOKEN_XYZ', text)
        self.assertNotIn('1234567890123456789', text)

    def test_existing_credentials_need_confirm_then_logout(self):
        cli = FakeCli()
        cli.authenticated = True
        cli.identity = {'kind': 'generic', 'app_key': 'OLDKEY123456'}
        service = sc.CredentialService(cli)
        res = service.save(CREDS)
        self.assertFalse(res['ok'])
        self.assertEqual(res['code'], 'already_configured')
        self.assertNotIn('logout', [c[0] for c in cli.calls])
        cli.calls.clear()
        res = service.save(CREDS, replace=True)
        self.assertTrue(res['ok'])
        self.assertEqual([c[0] for c in cli.calls[:3]], ['auth_status', 'logout', 'init_generic'])

    def test_init_error_redacts_secrets(self):
        cli = FakeCli(init_error=CliError('bad SECRET_ABC / TOKEN_XYZ / 1234567890123456789', exit_code=1))
        res = sc.CredentialService(cli).save(CREDS)
        self.assertFalse(res['ok'])
        self.assertFalse(res['saved'])
        for secret in CREDS.values():
            self.assertNotIn(secret, res['error'])

    def test_smoke_auth_failure_logs_out_and_fails(self):
        cli = FakeCli(smoke_error=CliError('token expired', exit_code=3))
        res = sc.CredentialService(cli).save(CREDS)
        self.assertFalse(res['ok'])
        self.assertFalse(res['saved'])
        self.assertIn(('logout',), cli.calls)
        self.assertIn('凭据校验失败', res['error'])

    def test_smoke_permission_failure_keeps_saved_with_warning(self):
        cli = FakeCli(smoke_error=CliError('应用无权限调用该接口', exit_code=1))
        res = sc.CredentialService(cli).save(CREDS)
        self.assertTrue(res['ok'])
        self.assertTrue(res['saved'])
        self.assertFalse(res['verified'])
        self.assertIn('只读接口验证失败', res['verify_message'])

    def test_secret_crossing_truncation_boundary_is_fully_redacted_on_init_error(self):
        secret = CREDS['app_secret']
        raw = 'P' * 271 + secret + 'Q' * 400
        exc = doudian_cli._parse_error(1, '', raw)
        cli = FakeCli(init_error=exc)
        res = sc.CredentialService(cli).save(CREDS)
        self.assertFalse(res['ok'])
        error = res['error']
        self.assertIn('***', error)
        self.assertNotIn(secret, error)
        for fragment in (secret[:1], secret[:3], secret[:5], secret[-5:]):
            if fragment != '*':
                self.assertNotIn(fragment, error)

    def test_secret_crossing_truncation_boundary_is_fully_redacted_on_logout_error(self):
        secret = CREDS['app_secret']
        raw = 'L' * 271 + secret + 'R' * 400
        cli = FakeCli(logout_error=doudian_cli._parse_error(1, '', raw))
        cli.authenticated = True
        cli.identity = {'kind': 'generic', 'app_key': 'OLDKEY123456'}
        res = sc.CredentialService(cli).save(CREDS, replace=True)
        self.assertFalse(res['ok'])
        error = res['error']
        self.assertIn('***', error)
        self.assertNotIn(secret, error)
        self.assertNotIn(secret[:5], error)

    def test_secret_crossing_truncation_boundary_is_fully_redacted_on_smoke_error(self):
        secret = CREDS['access_token']
        raw = 'S' * 271 + secret + 'T' * 400
        cli = FakeCli(smoke_error=doudian_cli._parse_error(1, '', raw))
        res = sc.CredentialService(cli).save(CREDS)
        self.assertTrue(res['ok'])
        message = res['verify_message']
        self.assertIn('***', message)
        self.assertNotIn(secret, message)
        self.assertNotIn(secret[:5], message)

    def test_status_error_redacted_and_keeps_exit_code(self):
        cli = FakeCli(auth_error=CliError('CLI_RAW_SENSITIVE_VALUE', exit_code=7,
                                          raw='CLI_RAW_SENSITIVE_VALUE'))
        res = sc.CredentialService(cli).status()
        self.assertFalse(res['ok'])
        self.assertFalse(res['authenticated'])
        self.assertEqual(res.get('exit_code'), 7)
        text = json.dumps(res, ensure_ascii=False)
        self.assertNotIn('CLI_RAW_SENSITIVE_VALUE', text)


class HttpTest(unittest.TestCase):
    def setUp(self):
        self.cli = FakeCli()
        self.service = sc.CredentialService(self.cli)
        self.token = 'test-token-123'
        self.server = sc.WizardServer(('127.0.0.1', 0), self.service, self.token, time.time() + 30,
                                      page_html='<html>wizard-page</html>')
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever, kwargs={'poll_interval': 0.05}, daemon=True)
        self.thread.start()
        self.base = f'http://127.0.0.1:{self.port}'

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)

    def test_requires_valid_token_and_local_host(self):
        code, _ = req(f'{self.base}/')
        self.assertEqual(code, 403)
        code, _ = req(f'{self.base}/api/status?t=wrong')
        self.assertEqual(code, 403)
        code, _ = req(f'{self.base}/?t={self.token}', headers={'Host': 'evil.example:80'})
        self.assertEqual(code, 403)
        code, body = req(f'{self.base}/?t={self.token}')
        self.assertEqual(code, 200)
        self.assertIn('wizard-page', body)

    def test_status_and_validation_failure_keep_server_open(self):
        code, body = req(f'{self.base}/api/status?t={self.token}')
        self.assertEqual(code, 200)
        self.assertFalse(json.loads(body)['authenticated'])
        code, body = req(f'{self.base}/api/save?t={self.token}', {'app_key': '', 'app_secret': '', 'access_token': ''})
        self.assertEqual(code, 400)
        self.assertIn('不能为空', json.loads(body)['error'])
        self.assertFalse(self.server.finished.is_set())

    def test_save_success_sets_finished_and_hides_secrets(self):
        code, body = req(f'{self.base}/api/save?t={self.token}', CREDS)
        self.assertEqual(code, 200)
        data = json.loads(body)
        self.assertTrue(data['ok'])
        for secret in CREDS.values():
            self.assertNotIn(secret, body)
        self.assertTrue(self.server.finished.is_set())
        code, status_body = req(f'{self.base}/api/status?t={self.token}')
        st = json.loads(status_body)
        self.assertTrue(st['authenticated'])
        self.assertEqual(st['app_key_masked'], '1234****6789')
        self.assertNotIn(CREDS['app_secret'], status_body)

    def test_existing_credential_returns_409_then_replace(self):
        self.cli.authenticated = True
        self.cli.identity = {'kind': 'generic', 'app_key': 'OLDKEY123456'}
        code, body = req(f'{self.base}/api/save?t={self.token}', CREDS)
        self.assertEqual(code, 409)
        self.assertEqual(json.loads(body)['code'], 'already_configured')
        self.assertFalse(self.server.finished.is_set())
        payload = dict(CREDS, replace=True)
        code, body = req(f'{self.base}/api/save?t={self.token}', payload)
        self.assertEqual(code, 200)
        self.assertTrue(json.loads(body)['ok'])
        self.assertTrue(self.server.finished.is_set())

    def test_bad_json_and_large_body(self):
        conn = http.client.HTTPConnection('127.0.0.1', self.port, timeout=5)
        conn.putrequest('POST', f'/api/save?t={self.token}')
        conn.putheader('Content-Length', '99999')
        conn.endheaders()
        self.assertEqual(conn.getresponse().status, 413)
        conn.close()
        request = urllib.request.Request(f'{self.base}/api/save?t={self.token}', data=b'not-json',
                                         headers={'Content-Type': 'application/json'})
        with self.assertRaises(urllib.error.HTTPError) as cm:
            urllib.request.urlopen(request, timeout=5)
        self.assertEqual(cm.exception.code, 400)

    def test_non_ascii_token_returns_403_instead_of_crashing(self):
        code, body = req(f'{self.base}/?t=%E4%B8%AD%E6%96%87')
        self.assertEqual(code, 403)
        self.assertFalse(json.loads(body)['ok'])
        code, _ = req(f'{self.base}/api/save?t=%E4%B8%AD%E6%96%87', CREDS)
        self.assertEqual(code, 403)

    def test_security_headers_present(self):
        with urllib.request.urlopen(f'{self.base}/?t={self.token}', timeout=5) as r:
            self.assertEqual(r.status, 200)
            self.assertEqual(r.headers.get('Referrer-Policy'), 'no-referrer')
            self.assertEqual(r.headers.get('X-Frame-Options'), 'DENY')

    def test_post_requires_json_content_type(self):
        code, body = req(f'{self.base}/api/save?t={self.token}', CREDS,
                         headers={'Content-Type': 'text/plain'})
        self.assertEqual(code, 415)
        self.assertFalse(json.loads(body)['ok'])
        code, body = req(f'{self.base}/api/save?t={self.token}', CREDS,
                         headers={'Content-Type': 'application/json; charset=utf-8'})
        self.assertEqual(code, 200)
        self.assertTrue(json.loads(body)['ok'])

    def test_post_with_matching_origin_is_allowed(self):
        code, body = req(f'{self.base}/api/save?t={self.token}', CREDS,
                         headers={'Origin': f'http://127.0.0.1:{self.port}'})
        self.assertEqual(code, 200)
        self.assertTrue(json.loads(body)['ok'])
        self.assertTrue(self.server.finished.is_set())

    def test_post_without_origin_keeps_non_browser_behavior(self):
        code, body = req(f'{self.base}/api/save?t={self.token}', CREDS)
        self.assertEqual(code, 200)
        self.assertTrue(json.loads(body)['ok'])

    def test_post_with_cross_origin_is_rejected_without_saving(self):
        for origin in (f'http://127.0.0.1:{self.port + 1}', 'http://evil.example',
                       f'https://127.0.0.1:{self.port}', 'null'):
            code, body = req(f'{self.base}/api/save?t={self.token}', CREDS,
                             headers={'Origin': origin})
            self.assertEqual(code, 403, origin)
            data = json.loads(body)
            self.assertFalse(data['ok'])
            self.assertNotIn(self.token, body)
            self.assertFalse(self.server.finished.is_set())
            self.assertNotIn('init_generic', [c[0] for c in self.cli.calls])
            self.assertNotIn('auth_status', [c[0] for c in self.cli.calls])

    def test_post_host_whitelist_still_rejects_evil_host_even_with_matching_origin(self):
        code, body = req(f'{self.base}/api/save?t={self.token}', CREDS,
                         headers={'Host': 'evil.example', 'Origin': 'http://evil.example'})
        self.assertEqual(code, 403)
        self.assertFalse(json.loads(body)['ok'])
        self.assertNotIn('init_generic', [c[0] for c in self.cli.calls])

    def test_replace_must_be_real_bool(self):
        self.cli.authenticated = True
        self.cli.identity = {'kind': 'generic', 'app_key': 'OLDKEY123456'}
        for bad in ('true', 1, None, []):
            code, body = req(f'{self.base}/api/save?t={self.token}', dict(CREDS, replace=bad))
            self.assertEqual(code, 400, bad)
            self.assertIn('replace', json.loads(body)['error'])
        self.assertNotIn('logout', [c[0] for c in self.cli.calls])
        code, body = req(f'{self.base}/api/save?t={self.token}', dict(CREDS, replace=True))
        self.assertEqual(code, 200)
        self.assertTrue(json.loads(body)['ok'])

    def test_finished_server_rejects_further_saves(self):
        code, body = req(f'{self.base}/api/save?t={self.token}', CREDS)
        self.assertEqual(code, 200)
        self.assertTrue(json.loads(body)['ok'])
        inits = len([c for c in self.cli.calls if c[0] == 'init_generic'])
        code, body = req(f'{self.base}/api/save?t={self.token}', dict(CREDS, replace=True))
        self.assertEqual(code, 409)
        data = json.loads(body)
        self.assertFalse(data['ok'])
        self.assertEqual(data.get('code'), 'finished')
        self.assertEqual(len([c for c in self.cli.calls if c[0] == 'init_generic']), inits)


class SlowCli(FakeCli):
    def __init__(self):
        super().__init__()
        self.init_started = threading.Event()
        self.release_init = threading.Event()

    def init_generic(self, app_key, app_secret, access_token):
        self.calls.append(('init_generic', app_key, app_secret, access_token))
        self.init_started.set()
        self.release_init.wait(timeout=5)
        self.authenticated = True
        self.identity = {'kind': 'generic', 'app_key': app_key, 'expires_at': '2027-01-01T00:00:00Z'}
        return {'ok': True}


class ConcurrencyTest(unittest.TestCase):
    def test_concurrent_slow_saves_are_serialized_and_second_rejected(self):
        cli = SlowCli()
        service = sc.CredentialService(cli)
        token = 'concurrent-token'
        server = sc.WizardServer(('127.0.0.1', 0), service, token, time.time() + 30,
                                 page_html='<html>wizard-page</html>')
        port = server.server_address[1]
        base = f'http://127.0.0.1:{port}'
        thread = threading.Thread(target=server.serve_forever, kwargs={'poll_interval': 0.05}, daemon=True)
        thread.start()
        results = {}

        def post(key):
            results[key] = req(f'{base}/api/save?t={token}', CREDS)

        try:
            first = threading.Thread(target=post, args=('a',))
            first.start()
            self.assertTrue(cli.init_started.wait(timeout=5))
            second = threading.Thread(target=post, args=('b',))
            second.start()
            time.sleep(0.3)
            cli.release_init.set()
            first.join(timeout=10)
            second.join(timeout=10)
        finally:
            cli.release_init.set()
            server.shutdown()
            server.server_close()
            thread.join(timeout=2)
        self.assertEqual(sorted([results['a'][0], results['b'][0]]), [200, 409])
        self.assertEqual(len([c for c in cli.calls if c[0] == 'init_generic']), 1)
        rejected = results['a'] if results['a'][0] == 409 else results['b']
        data = json.loads(rejected[1])
        self.assertFalse(data['ok'])
        self.assertEqual(data.get('code'), 'finished')


class SessionAndMainTest(unittest.TestCase):
    def test_write_session_uses_unique_temp_and_atomic_replace(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'setup-session.json'
            errors = []

            def write(i):
                try:
                    sc._write_session(path, {'i': i, 'url': f'http://127.0.0.1/?t=t{i}'})
                except Exception as exc:  # noqa: BLE001
                    errors.append(exc)

            threads = [threading.Thread(target=write, args=(i,)) for i in range(8)]
            for t in threads:
                t.start()
            for t in threads:
                t.join(timeout=5)
            self.assertEqual(errors, [])
            data = json.loads(path.read_text(encoding='utf-8'))
            self.assertIn('i', data)
            self.assertEqual(list(Path(tmp).iterdir()), [path])

    def test_status_output_strips_session_url_token(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'session.json'
            token = 'STATUS_SESSION_SECRET_TOKEN'
            sc._write_session(path, {
                'state': 'success', 'pid': 4321, 'port': 5555,
                'url': f'http://127.0.0.1:5555/?t={token}',
                'started_at': '2026-01-01T00:00:00+00:00',
                'deadline': 1234567890.0,
                'updated_at': '2026-01-01T00:01:00+00:00',
                'message': '凭据配置完成', 'authenticated': True,
                'app_key_masked': '1234****6789', 'kind': 'generic', 'exit_code': 0,
            })
            cli = FakeCli()
            cli.authenticated = True
            cli.identity = {'kind': 'generic', 'app_key': '1234567890123456789',
                            'expires_at': '2099-01-01T00:00:00Z'}
            buf = io.StringIO()
            with mock.patch.object(sc, 'DoudianCli', return_value=cli), contextlib.redirect_stdout(buf):
                code = sc.main(['--status', '--session-file', str(path)])
            self.assertEqual(code, 0)
            text = buf.getvalue()
            self.assertNotIn(token, text)
            out = json.loads(text)
            session = out['session']
            self.assertNotIn('url', session)
            self.assertNotIn('url', out['auth'])
            self.assertEqual(session['state'], 'success')
            self.assertEqual(session['pid'], 4321)
            self.assertEqual(session['port'], 5555)
            self.assertEqual(session['message'], '凭据配置完成')
            self.assertEqual(session['app_key_masked'], '1234****6789')

    def test_status_with_auth_error_is_redacted(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'session.json'
            cli = FakeCli(auth_error=CliError('RAW_CLI_SECRET', exit_code=4, raw='RAW_CLI_SECRET'))
            buf = io.StringIO()
            with mock.patch.object(sc, 'DoudianCli', return_value=cli), contextlib.redirect_stdout(buf):
                code = sc.main(['--status', '--session-file', str(path)])
            self.assertEqual(code, 1)
            out = json.loads(buf.getvalue())
            self.assertNotIn('RAW_CLI_SECRET', buf.getvalue())
            self.assertEqual(out['auth'].get('exit_code'), 4)

    def test_detach_hides_token_url_and_forwards_cli(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'session.json'
            token = 'DETACH_SECRET_TOKEN'
            captured = {}

            class FakeProc:
                pid = 9876

                def poll(self):
                    return None

            def fake_popen(args, **kwargs):
                captured['args'] = list(args)
                captured['kwargs'] = kwargs
                sc._write_session(path, {
                    'state': 'running', 'pid': 9876, 'port': 1234,
                    'url': f'http://127.0.0.1:1234/?t={token}',
                    'started_at': '2026-01-01T00:00:00+00:00', 'deadline': time.time() + 60,
                })
                return FakeProc()

            buf = io.StringIO()
            with mock.patch.object(sc.subprocess, 'Popen', side_effect=fake_popen), \
                    contextlib.redirect_stdout(buf):
                code = sc.main(['--detach', '--cli', 'custom-doudian-cli',
                                '--session-file', str(path)])
            self.assertEqual(code, 0)
            text = buf.getvalue()
            self.assertNotIn(token, text)
            self.assertNotIn('url', json.loads(text))
            out = json.loads(text)
            self.assertTrue(out['ok'])
            self.assertTrue(out['detached'])
            self.assertEqual(out['pid'], 9876)
            self.assertIn('--cli', captured['args'])
            idx = captured['args'].index('--cli')
            self.assertEqual(captured['args'][idx + 1], 'custom-doudian-cli')

    def test_serve_browser_failure_does_not_print_token_url(self):
        cli = FakeCli()
        service = sc.CredentialService(cli)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'session.json'
            err = io.StringIO()
            with mock.patch.object(sc.secrets, 'token_urlsafe', return_value='FIXED_TOKEN'), \
                    mock.patch.object(sc.webbrowser, 'open', return_value=False), \
                    contextlib.redirect_stderr(err):
                result = sc.serve(service, 0.05, open_browser=True, session_file=path)
            self.assertFalse(result.get('ok'))
            stderr = err.getvalue()
            self.assertNotIn('FIXED_TOKEN', stderr)
            self.assertNotIn('http://127.0.0.1', stderr)
            self.assertNotIn('?t=', stderr)
            session_text = path.read_text(encoding='utf-8')
            self.assertNotIn('FIXED_TOKEN', session_text)
            self.assertNotIn('url', json.loads(session_text))


class PageTest(unittest.TestCase):
    def test_page_has_password_fields_and_no_external_assets(self):
        html = (sc._HERE / 'setup_credentials.html').read_text(encoding='utf-8')
        for field in ('app_key', 'app_secret', 'access_token'):
            self.assertIn(f'id="{field}"', html)
            self.assertIn(f'for="{field}"', html)
        self.assertGreaterEqual(html.count('type="password"'), 3)
        self.assertNotIn('cdn.', html)
        self.assertNotIn('<script src', html)
        self.assertNotIn('<link ', html)

    def test_confirm_branch_returns_nested_submit_without_early_busy_reset(self):
        html = (sc._HERE / 'setup_credentials.html').read_text(encoding='utf-8')
        self.assertIn('function submit(replace)', html)
        self.assertIn('return api(', html)
        start = html.index('res.status === 409')
        end = html.index('if (body.ok)')
        branch = html[start:end]
        self.assertIn('return submit(true);', branch)
        self.assertNotIn('busy = false', branch)


if __name__ == '__main__':
    unittest.main()
