#!/usr/bin/env python3
"""Thin wrapper around the official doudian-open-cli. No signing, no secrets in logs."""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

EXE = 'doudian-open-cli'
_CREDENTIAL_RE = re.compile(r'[A-Za-z0-9._~+/=-]+')


class CliError(RuntimeError):
    def __init__(self, message, *, exit_code=None, code=None, body=None, raw=None):
        super().__init__(message)
        self.exit_code = exit_code
        self.code = code
        self.body = body if isinstance(body, dict) else {}
        self.raw = raw

    @property
    def is_permission_denied(self):
        body_code = self.body.get('sub_code') or self.body.get('code')
        return self.code == 'isv.app-permissions-insufficient' or body_code == 'isv.app-permissions-insufficient'


def _exec(argv):
    exe = shutil.which(argv[0])  # Windows 下是 .cmd
    if exe:
        argv = [exe, *argv[1:]]
    try:
        p = subprocess.run(argv, capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=120)
    except subprocess.TimeoutExpired:
        return 124, '', 'doudian-open-cli timeout'
    except OSError as exc:
        return 127, '', str(exc)
    return p.returncode, p.stdout or '', p.stderr or ''


def _parse_error(code, out, err):
    raw = (err or '').strip() or (out or '').strip()
    try:
        data = json.loads(raw)
    except (ValueError, TypeError):
        data = None
    if isinstance(data, dict):
        message = data.get('message') or data.get('msg') or data.get('sub_msg') or raw
        return CliError(f'doudian-open-cli 失败({code}): {message}', exit_code=code,
                        code=data.get('code') or data.get('sub_code'),
                        body=data.get('body') if isinstance(data.get('body'), dict) else data, raw=raw)
    return CliError(f'doudian-open-cli 失败({code}): {(raw or "无输出")[:500]}', exit_code=code, raw=raw)


def _load_json(text, code=0):
    try:
        return json.loads(text)
    except (ValueError, TypeError) as exc:
        raise CliError(f'doudian-open-cli 输出不是 JSON: {(text or "")[:200]}', exit_code=code, raw=text) from exc


class DoudianCli:
    def __init__(self, exec=_exec, exe=EXE):
        self._exec = exec
        self.exe = exe

    def api(self, method, path, data=None, *, dry_run=False):
        """Call an open-platform GET/POST API. Returns the wrapper's `data` (or the wrapper for dry-run)."""
        method = method.upper()
        if method not in ('GET', 'POST'):
            raise ValueError(f'不支持的 method: {method}')
        if not str(path).startswith('/'):
            raise ValueError(f'path 必须以 / 开头: {path}')
        argv = [self.exe, 'api', method, '--path', path, '--output', 'json']
        tmp = None
        if data is not None:
            fd, tmp = tempfile.mkstemp(prefix='doudian-api-', suffix='.json')
            with os.fdopen(fd, 'w', encoding='utf-8') as f:
                json.dump(data, f, ensure_ascii=False)
            argv += ['--data', '@' + Path(tmp).as_posix()]
        if dry_run:
            argv.append('--dry-run')
        try:
            code, out, err = self._exec(argv)
        finally:
            if tmp:
                try:
                    os.remove(tmp)
                except OSError:
                    pass
        if code != 0:
            raise _parse_error(code, out, err)
        result = _load_json(out, code)
        if isinstance(result, dict) and result.get('ok') is not True:
            raise _parse_error(code, out, err)
        if isinstance(result, dict) and 'data' in result:
            return result['data']
        return result

    def auth_status(self):
        result = _load_json(*self._raw([self.exe, 'auth', 'status', '--output', 'json']))
        if isinstance(result, dict) and result.get('ok') is False:
            raise CliError('doudian-open-cli 未登录或授权失效', code=result.get('code'), raw=json.dumps(result, ensure_ascii=False))
        return result

    def init_generic(self, app_key, app_secret, access_token):
        # Windows 下 doudian-open-cli 常是 .cmd shim，argv 中的元字符会被 cmd 解析；
        # CLI 只接受命令行传参，故先限制凭据字符集（禁止空白、引号、& | < > ^ % ! ( ) 等）。
        for label, value in (('app_key', app_key), ('app_secret', app_secret), ('access_token', access_token)):
            if not isinstance(value, str) or not _CREDENTIAL_RE.fullmatch(value):
                raise CliError(f'{label} 含不支持的字符（仅允许字母、数字和 . _ ~ + / = -）')
        argv = [self.exe, 'init', '--kind', 'generic', '--app-key', app_key, '--app-secret', app_secret,
                '--access-token', access_token, '--output', 'json']
        return self._simple(argv)

    def logout(self):
        return self._simple([self.exe, 'auth', 'logout', '--output', 'json'])

    def _simple(self, argv):
        code, out, err = self._exec(argv)
        if code != 0:
            raise _parse_error(code, out, err)
        result = _load_json(out, code)
        if isinstance(result, dict) and result.get('ok') is not True:
            raise _parse_error(code, out, err)
        return result

    def _raw(self, argv):
        code, out, err = self._exec(argv)
        if code != 0:
            raise _parse_error(code, out, err)
        return out, code


def error_text(exc, redact=None):
    """Short one-line reason for logs and Base writeback.

    传入 redact 时先对完整原始输出（优先 exc.raw）脱敏，再取首行截断，避免密钥跨截断边界残留片段。
    """
    text = str(exc).strip()
    raw = getattr(exc, 'raw', None)
    if redact is not None:
        source = raw if isinstance(raw, str) and raw.strip() else text
        text = str(redact(source) or '').strip()
    return text.splitlines()[0][:300] if text else type(exc).__name__
