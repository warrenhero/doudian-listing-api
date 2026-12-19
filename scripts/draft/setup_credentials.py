#!/usr/bin/env python3
"""本机凭据配置向导：浏览器填写 app_key / app_secret / access_token，后端调用 doudian-open-cli init --kind generic。

  python scripts/draft/setup_credentials.py            # 前台：打开本机页面并等待完成
  python scripts/draft/setup_credentials.py --detach   # 后台：立即返回状态，配置页在后台等待提交
  python scripts/draft/setup_credentials.py --status   # 只读查看会话/凭据状态

安全约束：只监听 127.0.0.1 随机端口；页面/API 带一次性随机 token；密钥只传给 CLI，不进日志/对话/磁盘。
"""
from __future__ import annotations

import argparse
import hmac
import json
import os
import secrets
import subprocess
import sys
import threading
import time
import webbrowser
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))

from doudian_cli import CliError, DoudianCli, error_text  # noqa: E402

PAGE_FILE = _HERE / 'setup_credentials.html'
SESSION_FILE = Path.home() / '.doudian-listing-prep' / 'setup-session.json'
MAX_BODY = 16384
FIELDS = (('app_key', 'App Key'), ('app_secret', 'App Secret'), ('access_token', 'Access Token'))


class CredentialError(ValueError):
    pass


def mask_key(key):
    text = str(key or '')
    if not text:
        return ''
    if len(text) >= 10:
        return f'{text[:4]}****{text[-4:]}'
    if len(text) >= 5:
        return f'{text[:2]}***{text[-2:]}'
    return '***'


def redact(text, secrets_list):
    out = str(text or '')
    for value in sorted({str(s) for s in secrets_list if s}, key=len, reverse=True):
        out = out.replace(value, '***')
    return out


def validate_credentials(data):
    if not isinstance(data, dict):
        raise CredentialError('请求格式错误')
    out = {}
    for key, label in FIELDS:
        value = data.get(key)
        if not isinstance(value, str) or not value.strip():
            raise CredentialError(f'{label} 不能为空')
        out[key] = value.strip()
    return out


def _is_expired(expires_at, now=None):
    if not isinstance(expires_at, str) or not expires_at.strip():
        return False
    text = expires_at.strip()
    if text.endswith('Z'):
        text = text[:-1] + '+00:00'
    try:
        moment = datetime.fromisoformat(text)
    except ValueError:
        return False
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment <= (now or datetime.now(timezone.utc))


def auth_summary(status):
    status = status if isinstance(status, dict) else {}
    data = status.get('data') if isinstance(status.get('data'), dict) else {}
    identity = status.get('identity') if isinstance(status.get('identity'), dict) else {}
    expires_at = identity.get('expires_at')
    authenticated = (bool(data.get('authenticated')) or identity.get('kind') in ('authorized', 'generic'))
    if _is_expired(expires_at):
        authenticated = False
    return {
        'authenticated': authenticated,
        'kind': identity.get('kind') if authenticated else None,
        'app_key_masked': mask_key(identity.get('app_key')) if authenticated else '',
        'expires_at': expires_at if authenticated else None,
    }


class CredentialService:
    def __init__(self, cli=None):
        self.cli = cli or DoudianCli()

    def status(self):
        try:
            return {'ok': True, **auth_summary(self.cli.auth_status())}
        except CliError as exc:
            out = {'ok': False, 'authenticated': False, 'error': '读取本机抖店凭据状态失败'}
            if exc.exit_code is not None:
                out['exit_code'] = exc.exit_code
            return out

    def _smoke(self, safe):
        try:
            self.cli.api('GET', '/product/listV2', {'page': 1, 'size': 1})
            return {'ok': True, 'message': '只读接口 /product/listV2 验证通过'}
        except CliError as exc:
            if exc.exit_code == 3:
                return {'ok': False, 'auth_failed': True,
                        'message': '凭据校验失败（无效或已过期）：' + safe(exc)}
            return {'ok': False, 'message': '凭据已保存，但只读接口验证失败：' + safe(exc)}

    def save(self, data, replace=False):
        if not isinstance(replace, bool):
            return {'ok': False, 'saved': False, 'error': 'replace 必须是布尔值'}
        try:
            creds = validate_credentials(data)
        except CredentialError as exc:
            return {'ok': False, 'saved': False, 'error': str(exc)}
        secrets_list = [creds['app_key'], creds['app_secret'], creds['access_token']]

        def safe(value):
            if isinstance(value, BaseException):
                return error_text(value, redact=lambda text: redact(text, secrets_list))
            text = redact(str(value or ''), secrets_list).strip()
            return text.splitlines()[0][:300] if text else ''

        current = self.status()
        if current.get('authenticated'):
            if not replace:
                return {'ok': False, 'code': 'already_configured', 'saved': False,
                        'error': '本机已有抖店凭据，确认覆盖后再提交'}
            try:
                self.cli.logout()
            except CliError as exc:
                return {'ok': False, 'saved': False, 'error': '清除旧凭据失败：' + safe(exc)}

        try:
            self.cli.init_generic(creds['app_key'], creds['app_secret'], creds['access_token'])
        except CliError as exc:
            return {'ok': False, 'saved': False, 'error': '保存凭据失败：' + safe(exc)}

        after = self.status()
        if not after.get('ok') or not after.get('authenticated'):
            err = safe(after.get('error') or '凭据未生效')
            return {'ok': False, 'saved': False, 'error': f'凭据保存后校验失败：{err}'}

        smoke = self._smoke(safe)
        if smoke.get('auth_failed'):
            try:
                self.cli.logout()
            except CliError:
                pass
            return {'ok': False, 'saved': False, 'error': smoke['message']}
        return {
            'ok': True, 'saved': True, 'authenticated': True, 'kind': after.get('kind'),
            'app_key_masked': after.get('app_key_masked'), 'expires_at': after.get('expires_at'),
            'verified': bool(smoke.get('ok')), 'verify_message': smoke.get('message'),
        }


class WizardServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, address, service, token, deadline, page_html=None):
        super().__init__(address, WizardHandler)
        self.service = service
        self.token = token
        self.deadline = deadline
        self.page_html = page_html if page_html is not None else PAGE_FILE.read_text(encoding='utf-8')
        self.finished = threading.Event()
        self.result = None
        self.save_lock = threading.Lock()


class WizardHandler(BaseHTTPRequestHandler):
    server: WizardServer

    def log_message(self, fmt, *args):  # 不记录请求路径，避免 URL token 落日志
        return

    def _allowed(self, parsed):
        host = (self.headers.get('Host') or '').rsplit(':', 1)[0].lower()
        if host not in ('127.0.0.1', 'localhost'):
            return False
        token = (parse_qs(parsed.query).get('t') or [''])[0]
        if not token:
            return False
        try:
            got = token.encode('ascii')
            want = str(self.server.token).encode('ascii')
        except UnicodeEncodeError:
            return False
        return hmac.compare_digest(got, want)

    def _origin_allowed(self):
        origin = (self.headers.get('Origin') or '').strip().lower()
        if not origin:
            return True
        host = (self.headers.get('Host') or '').strip().lower()
        return bool(host) and origin == f'http://{host}'

    def _send(self, status, body, content_type):
        data = body.encode('utf-8') if isinstance(body, str) else body
        self.send_response(status)
        self.send_header('Content-Type', content_type)
        self.send_header('Content-Length', str(len(data)))
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('Referrer-Policy', 'no-referrer')
        self.send_header('X-Frame-Options', 'DENY')
        self.send_header('Content-Security-Policy',
                         "default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; "
                         "connect-src 'self'; form-action 'none'; base-uri 'none'; frame-ancestors 'none'")
        self.end_headers()
        self.wfile.write(data)

    def _json(self, status, body):
        self._send(status, json.dumps(body, ensure_ascii=False), 'application/json; charset=utf-8')

    def do_GET(self):
        parsed = urlparse(self.path)
        if not self._allowed(parsed):
            self._json(403, {'ok': False, 'error': '无效或过期的本机配置链接'})
            return
        if parsed.path == '/':
            self._send(200, self.server.page_html, 'text/html; charset=utf-8')
            return
        if parsed.path == '/api/status':
            body = dict(self.server.service.status())
            body['ok'] = True
            body['seconds_left'] = max(0, int(self.server.deadline - time.time()))
            self._json(200, body)
            return
        self._json(404, {'ok': False, 'error': 'not found'})

    def do_POST(self):
        parsed = urlparse(self.path)
        if not self._allowed(parsed):
            self._json(403, {'ok': False, 'error': '无效或过期的本机配置链接'})
            return
        if not self._origin_allowed():
            self._json(403, {'ok': False, 'error': '拒绝跨源配置请求'})
            return
        if parsed.path != '/api/save':
            self._json(404, {'ok': False, 'error': 'not found'})
            return
        try:
            length = int(self.headers.get('Content-Length') or 0)
        except ValueError:
            length = -1
        if length < 0 or length > MAX_BODY:
            self._json(413, {'ok': False, 'error': '请求体过大'})
            return
        ctype = (self.headers.get('Content-Type') or '').split(';', 1)[0].strip().lower()
        if ctype != 'application/json':
            self._json(415, {'ok': False, 'error': 'Content-Type 必须为 application/json'})
            return
        try:
            data = json.loads((self.rfile.read(length) or b'{}').decode('utf-8'))
        except (ValueError, UnicodeDecodeError):
            self._json(400, {'ok': False, 'error': '请求格式错误'})
            return
        if not isinstance(data, dict):
            self._json(400, {'ok': False, 'error': '请求格式错误'})
            return
        replace = data.get('replace', False)
        if not isinstance(replace, bool):
            self._json(400, {'ok': False, 'error': 'replace 必须是布尔值'})
            return
        with self.server.save_lock:
            if self.server.finished.is_set():
                self._json(409, {'ok': False, 'code': 'finished',
                                 'error': '凭据配置已完成，不能重复提交'})
                return
            result = self.server.service.save(data, replace=replace)
            if result.get('code') == 'already_configured':
                status_code = 409
            elif result.get('ok'):
                status_code = 200
            else:
                status_code = 400
            if result.get('ok'):
                self.server.result = result
            self._json(status_code, result)
            if result.get('ok'):
                self.server.finished.set()


def _now():
    return datetime.now(timezone.utc).astimezone().isoformat(timespec='seconds')


def _write_session(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(data, ensure_ascii=False, indent=2).encode('utf-8')
    for _ in range(10):
        tmp = path.with_name(f'.{path.name}.{os.getpid()}.{secrets.token_hex(6)}.tmp')
        try:
            fd = os.open(tmp, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        except FileExistsError:
            continue
        try:
            with os.fdopen(fd, 'wb') as f:
                f.write(payload)
            for attempt in range(20):
                try:
                    os.replace(tmp, path)
                    return
                except PermissionError:
                    if attempt == 19:
                        raise
                    time.sleep(0.01)
        except BaseException:
            try:
                tmp.unlink()
            except OSError:
                pass
            raise
    raise OSError('无法创建临时会话文件')


def read_session(path):
    try:
        data = json.loads(Path(path).read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


_SESSION_PUBLIC_KEYS = ('state', 'pid', 'port', 'started_at', 'deadline', 'updated_at', 'message',
                        'authenticated', 'app_key_masked', 'kind', 'exit_code')


def _public_session(session):
    if not isinstance(session, dict):
        return None
    return {key: session[key] for key in _SESSION_PUBLIC_KEYS if key in session}


def serve(service, timeout, open_browser=True, session_file=None, token=None, page_html=None):
    token = token or secrets.token_urlsafe(24)
    deadline = time.time() + timeout
    server = WizardServer(('127.0.0.1', 0), service, token, deadline, page_html=page_html)
    port = server.server_address[1]
    url = f'http://127.0.0.1:{port}/?t={token}'
    if session_file:
        _write_session(session_file, {'state': 'running', 'pid': os.getpid(), 'url': url, 'port': port,
                                      'started_at': _now(), 'deadline': deadline})
    opened = False
    if open_browser:
        try:
            opened = bool(webbrowser.open(url))
        except Exception:
            opened = False
    if not opened:
        print('无法自动打开本机浏览器；请检查浏览器设置后重新运行配置向导，或运行 --status 查看会话状态',
              file=sys.stderr, flush=True)
    server.timeout = 0.5
    try:
        while not server.finished.is_set() and time.time() < deadline:
            server.handle_request()
    finally:
        server.server_close()
    if server.finished.is_set():
        result = dict(server.result or {'ok': False, 'error': '未返回结果'})
    else:
        result = {'ok': False, 'saved': False, 'error': '等待超时，请重新打开配置页面'}
    if session_file:
        _write_session(session_file, {
            'state': 'success' if result.get('ok') else 'failed', 'updated_at': _now(),
            'message': result.get('error') or result.get('verify_message') or '凭据配置完成',
            'authenticated': bool(result.get('authenticated')), 'app_key_masked': result.get('app_key_masked', ''),
            'kind': result.get('kind'), 'exit_code': 0 if result.get('ok') else 1,
        })
    return result


def start_detached(timeout, open_browser, session_file, cli=None):
    session_file = Path(session_file)
    try:
        session_file.unlink()
    except OSError:
        pass
    args = [sys.executable, str(Path(__file__).resolve()), '--serve-only', '--timeout', str(timeout),
            '--session-file', str(session_file)]
    if not open_browser:
        args.append('--no-browser')
    if cli:
        args += ['--cli', str(cli)]
    kwargs = {'stdin': subprocess.DEVNULL, 'stdout': subprocess.DEVNULL, 'stderr': subprocess.DEVNULL}
    if os.name == 'nt':
        kwargs['creationflags'] = (getattr(subprocess, 'DETACHED_PROCESS', 0)
                                   | getattr(subprocess, 'CREATE_NEW_PROCESS_GROUP', 0))
    else:
        kwargs['start_new_session'] = True
    proc = subprocess.Popen(args, **kwargs)
    deadline = time.time() + 8
    session = None
    while time.time() < deadline:
        session = read_session(session_file)
        if session and session.get('state') == 'running' and session.get('url'):
            break
        if proc.poll() is not None:
            break
        time.sleep(0.1)
    if not session or session.get('state') != 'running' or not session.get('url'):
        return {'ok': False, 'error': '配置页面启动失败，请在前台运行 setup_credentials.py 查看错误'}
    return {'ok': True, 'detached': True, 'pid': session.get('pid') or proc.pid,
            'message': '配置页面已在本机浏览器打开；请客户在页面上填写，完成后运行 --status 或重新自检'}


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, 'reconfigure'):
            stream.reconfigure(encoding='utf-8')
    env_session = os.environ.get('ANGE_SETUP_SESSION')
    ap = argparse.ArgumentParser(description='抖店开放平台凭据本机配置向导（通用型 app_key/app_secret/access_token）')
    ap.add_argument('--detach', action='store_true', help='后台启动配置页并立即返回状态')
    ap.add_argument('--serve-only', action='store_true', help='内部参数：前台运行服务（不打印结果）')
    ap.add_argument('--status', action='store_true', help='只读查看当前凭据与会话状态')
    ap.add_argument('--no-browser', action='store_true', help='不自动打开浏览器（测试/排障）')
    ap.add_argument('--timeout', type=int, default=600, help='等待页面提交的秒数（默认 600）')
    ap.add_argument('--session-file', default=env_session or str(SESSION_FILE))
    ap.add_argument('--cli', default=None, help='doudian-open-cli 可执行文件名')
    args = ap.parse_args(argv)
    cli = DoudianCli(exe=args.cli) if args.cli else DoudianCli()
    service = CredentialService(cli)

    if args.status:
        session = _public_session(read_session(args.session_file))
        auth = service.status()
        out = {'ok': bool(auth.get('ok')), 'authenticated': bool(auth.get('authenticated')),
               'auth': auth, 'session': session}
        print(json.dumps(out, ensure_ascii=False))
        return 0 if out['authenticated'] else 1

    if args.detach:
        result = start_detached(args.timeout, not args.no_browser, args.session_file, cli=args.cli)
        print(json.dumps(result, ensure_ascii=False))
        return 0 if result.get('ok') else 1

    result = serve(service, args.timeout, open_browser=not args.no_browser, session_file=args.session_file)
    if args.serve_only:
        return 0 if result.get('ok') else 1
    out = {k: result.get(k) for k in ('ok', 'saved', 'authenticated', 'kind', 'app_key_masked', 'expires_at',
                                      'verified', 'verify_message', 'error') if k in result}
    print(json.dumps(out, ensure_ascii=False))
    return 0 if result.get('ok') else 1


if __name__ == '__main__':
    sys.exit(main())
