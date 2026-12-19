#!/usr/bin/env python3
"""Upload local images into the Douyin material center and return byte_urls.

Flow (official CLI + material center docs, article 1719):
  /open/materialToken -> ApplyImageUpload GET -> PUT binary -> /material/uploadImageSync
  -> poll /material/queryMaterialDetail until audit_status=3 (byte_url available).
Material results are cached by file sha256 in a local JSON state file; pending material_ids resume polling.
"""
from __future__ import annotations

import hashlib
import json
import time
import urllib.error
import urllib.request
import zlib
from pathlib import Path

import base_gateway

ALLOWED_EXT = ('.jpg', '.jpeg', '.png')
STATE_LOCK_TIMEOUT = 10.0


class MaterialError(RuntimeError):
    pass


class MaterialPending(MaterialError):
    def __init__(self, material_id, status):
        super().__init__(f'素材待审核：material_id={material_id}（audit_status={status}）')
        self.material_id = str(material_id)
        self.status = status


class MaterialRejected(MaterialError):
    def __init__(self, material_id, reason=''):
        super().__init__(f'素材审核拒绝：material_id={material_id}{("：" + reason) if reason else ""}')
        self.material_id = str(material_id)


def crc32_hex(data: bytes) -> str:
    return format(zlib.crc32(data) & 0xffffffff, '08x')


def safe_material_name(path: Path) -> str:
    ext = path.suffix.lower()
    stem = path.stem[:max(1, 50 - len(ext))]
    return stem + ext


def _put_ok(resp) -> bool:
    if not isinstance(resp, dict) or not resp:
        return False
    err = resp.get('error') if isinstance(resp.get('error'), dict) else {}
    if 'success' in resp:
        success = resp.get('success')
        if isinstance(success, bool):
            return False
        try:
            if success is None or int(success) != 0:
                return False
        except (TypeError, ValueError):
            return False
        try:
            return int(err.get('error_code') or 0) == 0
        except (TypeError, ValueError):
            return False
    # 非空对象但没有 success：仅接受明确的成功字段
    for key in ('error_code', 'code'):
        if key in resp:
            try:
                return int(resp.get(key)) == 0
            except (TypeError, ValueError):
                return False
    if 'status' in resp:
        try:
            return int(resp.get('status')) in (0, 200)
        except (TypeError, ValueError):
            return False
    if err:
        try:
            return int(err.get('error_code')) == 0
        except (TypeError, ValueError):
            return False
    return False


class UrllibHttp:
    """Minimal HTTP client for ImageX; injectable for tests."""

    def __init__(self, timeout=30):
        self.timeout = timeout

    def _open(self, req):
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                status = resp.status
                try:
                    body = resp.read()
                except Exception as exc:
                    raise MaterialError(f'ImageX 读取响应失败: {exc}') from exc
                return status, body
        except MaterialError:
            raise
        except urllib.error.HTTPError as exc:
            try:
                body = exc.read()
            except Exception as read_exc:
                raise MaterialError(f'ImageX 读取错误响应失败: {read_exc}') from read_exc
            return exc.code, body
        except urllib.error.URLError as exc:
            raise MaterialError(f'ImageX 请求失败: {exc.reason}') from exc
        except OSError as exc:
            raise MaterialError(f'ImageX 请求失败: {exc}') from exc

    def get_json(self, url):
        status, body = self._open(urllib.request.Request(url, headers={'User-Agent': 'doudian-listing-api/1.0'}))
        if status != 200:
            raise MaterialError(f'ImageX ApplyImageUpload 失败({status}): {body[:300]!r}')
        try:
            return json.loads(body.decode('utf-8'))
        except ValueError as exc:
            raise MaterialError(f'ImageX ApplyImageUpload 返回非 JSON: {body[:200]!r}') from exc

    def put(self, url, data, headers):
        req = urllib.request.Request(url, data=data, method='PUT', headers=headers)
        status, body = self._open(req)
        if status != 200:
            raise MaterialError(f'ImageX 上传失败({status}): {body[:300]!r}')
        try:
            return json.loads(body.decode('utf-8'))
        except ValueError:
            return {'success': 0}


def imagex_upload(cli, path: Path, http, data=None) -> str:
    """Upload bytes to ImageX and return the file_uri (StoreUri) for /material/uploadImageSync."""
    path = Path(path)
    ext = path.suffix.lower()
    if ext not in ALLOWED_EXT:
        raise MaterialError(f'图片格式不支持（仅 JPEG/PNG）：{path.name}')
    token = cli.api('GET', '/open/materialToken', {'upload_num': 1, 'file_extension': ext, 'biz_type': 1})
    auth_query = token.get('auth_query') if isinstance(token, dict) else None
    if not auth_query:
        raise MaterialError('materialToken 未返回 auth_query')
    applied = http.get_json(auth_query)
    address = ((applied or {}).get('Result') or {}).get('UploadAddress') or {}
    infos = address.get('StoreInfos') or []
    hosts = address.get('UploadHosts') or []
    if not infos or not hosts or not infos[0].get('StoreUri') or not infos[0].get('Auth'):
        raise MaterialError('ImageX ApplyImageUpload 未返回上传地址')
    info = infos[0]
    if data is None:
        data = path.read_bytes()
    resp = http.put(f"https://{hosts[0]}/{info['StoreUri']}", data, {
        'Authorization': info['Auth'],
        'Content-CRC32': crc32_hex(data),
        'Content-Type': 'application/octet-stream',
    })
    if not _put_ok(resp):
        raise MaterialError(f'ImageX 上传返回失败：{str(resp)[:200]}')
    return info['StoreUri']


class MaterialUploader:
    def __init__(self, cli, state_path, http=None, sleep=time.sleep,
                 poll_attempts=15, poll_interval=2.0, folder_id='0'):
        self.cli = cli
        self.state_path = Path(state_path)
        self.http = http or UrllibHttp()
        self.sleep = sleep
        self.poll_attempts = poll_attempts
        self.poll_interval = poll_interval
        self.folder_id = folder_id
        self.state = self._load()

    def _load(self):
        try:
            data = json.loads(self.state_path.read_text(encoding='utf-8'))
            if isinstance(data, dict) and isinstance(data.get('materials'), dict):
                return data
        except (OSError, ValueError):
            pass
        return {'materials': {}}

    def _save(self):
        self.state_path.parent.mkdir(parents=True, exist_ok=True)
        with base_gateway.exclusive_file_lock(self.state_path, timeout=STATE_LOCK_TIMEOUT):
            disk = self._load()
            disk_materials = disk.get('materials') if isinstance(disk.get('materials'), dict) else {}
            local_materials = (self.state.get('materials')
                               if isinstance(self.state, dict) and isinstance(self.state.get('materials'), dict)
                               else {})
            merged = dict(disk_materials)
            merged.update(local_materials)
            disk['materials'] = merged
            base_gateway.atomic_write_text(
                self.state_path,
                json.dumps(disk, ensure_ascii=False, indent=1),
            )
            self.state = disk

    def _detail(self, material_id):
        data = self.cli.api('GET', '/material/queryMaterialDetail', {'material_id': str(material_id)})
        info = data.get('material_info') if isinstance(data, dict) and isinstance(data.get('material_info'), dict) else data
        if not isinstance(info, dict):
            raise MaterialError(f'queryMaterialDetail 返回异常：{str(data)[:200]}')
        return info

    def _poll(self, sha, entry):
        mid = str(entry['material_id'])
        status = int(entry.get('audit_status') or 0)
        for attempt in range(max(1, self.poll_attempts)):
            info = self._detail(mid)
            status = int(info.get('audit_status') or 0)
            url = info.get('byte_url') or ''
            if status == 3 and url:
                entry.update(audit_status=3, url=url)
                self.state['materials'][sha] = entry
                self._save()
                return url
            if status == 4:
                entry.update(audit_status=4, url='')
                self.state['materials'][sha] = entry
                self._save()
                raise MaterialRejected(mid, info.get('audit_reject_desc') or '')
            if attempt < self.poll_attempts - 1:
                self.sleep(self.poll_interval)
        entry.update(audit_status=status, url='')
        self.state['materials'][sha] = entry
        self._save()
        raise MaterialPending(mid, status)

    def _upload_new(self, sha, path, data):
        name = safe_material_name(path)
        file_uri = imagex_upload(self.cli, path, self.http, data=data)
        res = self.cli.api('POST', '/material/uploadImageSync', {
            'folder_id': self.folder_id, 'file_uri': file_uri,
            'material_name': name, 'need_distinct': True})
        if not isinstance(res, dict):
            raise MaterialError(f'uploadImageSync 返回异常：{str(res)[:200]}')
        mid = str(res.get('material_id') or '')
        status = int(res.get('audit_status') or 0)
        url = res.get('byte_url') or ''
        entry = {'material_id': mid, 'audit_status': status, 'url': url,
                 'path': str(path), 'sha256': sha, 'size': len(data)}
        if status == 3 and url:
            self.state['materials'][sha] = entry
            self._save()
            return url
        if status == 4:
            self.state['materials'][sha] = entry
            self._save()
            raise MaterialRejected(mid, '')
        if not mid:
            raise MaterialError(f'uploadImageSync 未返回 material_id：{str(res)[:200]}')
        self.state['materials'][sha] = entry
        self._save()
        return self._poll(sha, entry)

    def url_for(self, path) -> str:
        """Return a material-center byte_url for the local image; uploads only when not cached."""
        path = Path(path)
        data = path.read_bytes()
        sha = hashlib.sha256(data).hexdigest()
        entry = self.state['materials'].get(sha)
        if entry and entry.get('url'):
            return entry['url']
        if entry and entry.get('material_id'):
            status = int(entry.get('audit_status') or 0)
            if status == 4:
                raise MaterialRejected(entry['material_id'])
            return self._poll(sha, dict(entry, path=str(path), sha256=sha, size=len(data)))
        return self._upload_new(sha, path, data)
