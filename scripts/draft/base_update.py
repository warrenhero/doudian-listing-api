#!/usr/bin/env python3
"""Write draft state back to the customer Base via lark-cli. update(record_id, fields) matches base_writeback."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import uuid
from pathlib import Path

EXE = 'lark-cli'
SELECT_FIELDS = frozenset({'草稿状态'})
PAYLOAD_DIR = '.lark_payload'  # lark-cli 只接受 cwd 相对 @file


class BaseUpdateError(RuntimeError):
    pass


def _exec(argv):
    exe = shutil.which(argv[0])
    if exe:
        argv = [exe, *argv[1:]]
    try:
        p = subprocess.run(argv, capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=60)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise BaseUpdateError(f'lark-cli 调用失败：{exc}') from exc
    return p.returncode, p.stdout, p.stderr


def encode_fields(fields):
    out = {}
    for key, value in (fields or {}).items():
        if key in SELECT_FIELDS and not isinstance(value, list):
            out[key] = [value]
        else:
            out[key] = value
    return out


class BaseUpdater:
    def __init__(self, base_token, table_id, exec=_exec):
        self.base_token, self.table_id, self._exec = base_token, table_id, exec

    def __call__(self, record_id, fields):
        return self.update(record_id, fields)

    def update(self, record_id, fields):
        body = json.dumps({'update_records': {record_id: encode_fields(fields)}}, ensure_ascii=False)
        os.makedirs(PAYLOAD_DIR, exist_ok=True)
        path = f'{PAYLOAD_DIR}/{uuid.uuid4().hex}.json'
        try:
            with open(path, 'w', encoding='utf-8') as f:
                f.write(body)
            argv = [EXE, 'base', '+record-batch-update', '--base-token', self.base_token,
                    '--table-id', self.table_id, '--as', 'user', '--format', 'json', '--json', '@' + path]
            code, out, err = self._exec(argv)
        finally:
            try:
                os.remove(path)
                os.rmdir(PAYLOAD_DIR)  # 仅在为空时成功
            except OSError:
                pass
        if code != 0:
            raise BaseUpdateError(f'lark-cli 退出码 {code}: {(err or out).strip()[:300]}')
        try:
            result = json.loads(out)
        except ValueError as exc:
            raise BaseUpdateError(f'lark-cli 输出不是 JSON: {out[:200]}') from exc
        if not isinstance(result, dict) or result.get('ok') is not True:
            raise BaseUpdateError(f'lark-cli 返回失败: {out[:500]}')
        return result
