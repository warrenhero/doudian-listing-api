#!/usr/bin/env python3
"""Offline tests for material upload flow (token -> ImageX PUT -> uploadImageSync -> queryMaterialDetail)."""
import hashlib
import json
import tempfile
import unittest
import zlib
from pathlib import Path
from unittest import mock

import material_upload

PNG = b'\x89PNG\r\n\x1a\n' + b'test-image-bytes'


class FakeCli:
    def __init__(self, responses):
        self.responses = responses
        self.calls = []

    def api(self, method, path, data=None, **kw):
        self.calls.append((method, path, data))
        value = self.responses[path]
        if callable(value):
            return value(method, path, data)
        if isinstance(value, list):
            return value.pop(0)
        return value


class FakeHttp:
    def __init__(self, apply=None, put=None):
        self.apply = apply or {
            'Result': {'UploadAddress': {
                'StoreInfos': [{'StoreUri': 'tos-cn-i-x/abc.png', 'Auth': 'auth-token'}],
                'UploadHosts': ['tos-host.example']}},
            'ResponseMetadata': {}}
        self.put_result = {'success': 0, 'error': {'error_code': 0}} if put is None else put
        self.gets, self.puts = [], []

    def get_json(self, url):
        self.gets.append(url)
        return self.apply

    def put(self, url, data, headers):
        self.puts.append((url, data, dict(headers)))
        return self.put_result


def make_uploader(tmp, responses, http=None, attempts=3, interval=0):
    cli = FakeCli(responses)
    state = Path(tmp) / 'state.json'
    up = material_upload.MaterialUploader(cli, state, http=http or FakeHttp(),
                                          sleep=lambda s: None, poll_attempts=attempts, poll_interval=interval)
    return cli, up, state


class UploadFlowTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.img = Path(self.tmp.name) / '主图.png'
        self.img.write_bytes(PNG)

    def test_full_upload_and_poll(self):
        http = FakeHttp()
        cli, up, state = make_uploader(self.tmp.name, {
            '/open/materialToken': {'auth_query': 'https://imagex.example/apply'},
            '/material/uploadImageSync': {'material_id': 'm1', 'audit_status': 1, 'byte_url': ''},
            '/material/queryMaterialDetail': {'material_info': {'material_id': 'm1', 'audit_status': 3,
                                                                'byte_url': 'https://img.example/obj/a.png'}},
        }, http)
        url = up.url_for(self.img)
        self.assertEqual(url, 'https://img.example/obj/a.png')
        self.assertEqual(cli.calls[0], ('GET', '/open/materialToken',
                                        {'upload_num': 1, 'file_extension': '.png', 'biz_type': 1}))
        self.assertEqual(http.gets, ['https://imagex.example/apply'])
        put_url, put_data, headers = http.puts[0]
        self.assertEqual(put_url, 'https://tos-host.example/tos-cn-i-x/abc.png')
        self.assertEqual(put_data, PNG)
        self.assertEqual(headers['Authorization'], 'auth-token')
        self.assertEqual(headers['Content-CRC32'], format(zlib.crc32(PNG) & 0xffffffff, '08x'))
        sync = cli.calls[1]
        self.assertEqual(sync[1], '/material/uploadImageSync')
        self.assertEqual(sync[2]['file_uri'], 'tos-cn-i-x/abc.png')
        self.assertTrue(sync[2]['need_distinct'])
        self.assertLessEqual(len(sync[2]['material_name']), 50)
        saved = json.loads(state.read_text(encoding='utf-8'))
        sha = hashlib.sha256(PNG).hexdigest()
        self.assertEqual(saved['materials'][sha]['url'], 'https://img.example/obj/a.png')

    def test_cache_hit_skips_cli_and_http(self):
        http = FakeHttp()
        cli, up, _ = make_uploader(self.tmp.name, {
            '/open/materialToken': {'auth_query': 'https://imagex.example/apply'},
            '/material/uploadImageSync': {'material_id': 'm1', 'audit_status': 3, 'byte_url': 'https://img.example/a.png'},
        }, http)
        self.assertEqual(up.url_for(self.img), 'https://img.example/a.png')
        n = len(cli.calls)
        up2 = material_upload.MaterialUploader(cli, up.state_path, http=http, sleep=lambda s: None)
        self.assertEqual(up2.url_for(self.img), 'https://img.example/a.png')
        self.assertEqual(len(cli.calls), n)

    def test_direct_audit_pass_without_poll(self):
        cli, up, _ = make_uploader(self.tmp.name, {
            '/open/materialToken': {'auth_query': 'https://imagex.example/apply'},
            '/material/uploadImageSync': {'material_id': 'm1', 'audit_status': 3, 'byte_url': 'https://img.example/a.png'},
        })
        self.assertEqual(up.url_for(self.img), 'https://img.example/a.png')
        self.assertEqual([c[1] for c in cli.calls], ['/open/materialToken', '/material/uploadImageSync'])

    def test_pending_after_poll_raises_and_keeps_material_id(self):
        cli, up, state = make_uploader(self.tmp.name, {
            '/open/materialToken': {'auth_query': 'https://imagex.example/apply'},
            '/material/uploadImageSync': {'material_id': 'm1', 'audit_status': 1, 'byte_url': ''},
            '/material/queryMaterialDetail': {'material_info': {'material_id': 'm1', 'audit_status': 2, 'byte_url': ''}},
        }, attempts=2)
        with self.assertRaises(material_upload.MaterialPending) as cm:
            up.url_for(self.img)
        self.assertEqual(cm.exception.material_id, 'm1')
        sha = hashlib.sha256(PNG).hexdigest()
        entry = json.loads(state.read_text(encoding='utf-8'))['materials'][sha]
        self.assertEqual(entry['material_id'], 'm1')
        self.assertEqual(entry['audit_status'], 2)

    def test_resume_pending_material_without_reupload(self):
        state = Path(self.tmp.name) / 'state.json'
        sha = hashlib.sha256(PNG).hexdigest()
        state.write_text(json.dumps({'materials': {sha: {'material_id': 'm-old', 'audit_status': 2, 'url': ''}}}),
                         encoding='utf-8')
        cli, up, _ = make_uploader(self.tmp.name, {
            '/material/queryMaterialDetail': {'material_info': {'material_id': 'm-old', 'audit_status': 3,
                                                                'byte_url': 'https://img.example/ready.png'}},
        })
        self.assertEqual(up.url_for(self.img), 'https://img.example/ready.png')
        self.assertEqual([c[1] for c in cli.calls], ['/material/queryMaterialDetail'])

    def test_rejected_raises(self):
        cli, up, _ = make_uploader(self.tmp.name, {
            '/open/materialToken': {'auth_query': 'https://imagex.example/apply'},
            '/material/uploadImageSync': {'material_id': 'm1', 'audit_status': 4, 'byte_url': ''},
        })
        with self.assertRaises(material_upload.MaterialRejected):
            up.url_for(self.img)

    def test_bad_put_response_raises(self):
        http = FakeHttp(put={'success': -1, 'error': {'error_code': 4000, 'message': 'bad crc'}})
        cli, up, _ = make_uploader(self.tmp.name, {
            '/open/materialToken': {'auth_query': 'https://imagex.example/apply'},
        }, http)
        with self.assertRaises(material_upload.MaterialError):
            up.url_for(self.img)

    def test_empty_put_object_is_not_success(self):
        for bad in ({}, {'error': {}}, {'unexpected': 'ok'}):
            http = FakeHttp(put=bad)
            cli, up, _ = make_uploader(self.tmp.name, {
                '/open/materialToken': {'auth_query': 'https://imagex.example/apply'},
            }, http)
            with self.assertRaises(material_upload.MaterialError, msg=repr(bad)):
                up.url_for(self.img)

    def test_put_response_explicit_success_fields_accepted(self):
        for ok in ({'success': 0, 'error': {'error_code': 0}}, {'error': {'error_code': 0}}, {'code': 0}):
            http = FakeHttp(put=ok)
            cli, up, _ = make_uploader(self.tmp.name, {
                '/open/materialToken': {'auth_query': 'https://imagex.example/apply'},
                '/material/uploadImageSync': {'material_id': 'm1', 'audit_status': 3, 'byte_url': 'https://img.example/a.png'},
            }, http)
            self.assertEqual(up.url_for(self.img), 'https://img.example/a.png')

    def test_url_for_reads_file_bytes_once(self):
        original = Path.read_bytes
        reads = []

        def counting(path):
            reads.append(str(path))
            return original(path)

        with mock.patch.object(Path, 'read_bytes', counting):
            cli, up, _ = make_uploader(self.tmp.name, {
                '/open/materialToken': {'auth_query': 'https://imagex.example/apply'},
                '/material/uploadImageSync': {'material_id': 'm1', 'audit_status': 3, 'byte_url': 'https://img.example/a.png'},
            })
            up.url_for(self.img)
        self.assertEqual(len([r for r in reads if Path(r).name == '主图.png']), 1)

    def test_urlopen_read_error_wrapped_as_material_error(self):
        class BrokenResp:
            status = 200

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def read(self):
                raise OSError('connection reset while reading')

        with mock.patch('urllib.request.urlopen', return_value=BrokenResp()):
            with self.assertRaises(material_upload.MaterialError) as cm:
                material_upload.UrllibHttp().get_json('https://imagex.example/apply')
        self.assertIn('读取响应失败', str(cm.exception))

    def test_two_instances_merge_entries_when_second_saves_from_stale_state(self):
        img2 = Path(self.tmp.name) / '颜色.png'
        img2.write_bytes(PNG + b'2')
        state = Path(self.tmp.name) / 'state.json'
        http = FakeHttp()

        def cli_for(material_id, url):
            return FakeCli({
                '/open/materialToken': {'auth_query': 'https://imagex.example/apply'},
                '/material/uploadImageSync': {'material_id': material_id, 'audit_status': 3, 'byte_url': url},
            })

        up1 = material_upload.MaterialUploader(cli_for('m1', 'https://img.example/1.png'), state,
                                               http=http, sleep=lambda s: None)
        up2 = material_upload.MaterialUploader(cli_for('m2', 'https://img.example/2.png'), state,
                                               http=http, sleep=lambda s: None)
        self.assertEqual(up1.url_for(self.img), 'https://img.example/1.png')
        self.assertEqual(up2.url_for(img2), 'https://img.example/2.png')
        saved = json.loads(state.read_text(encoding='utf-8'))
        self.assertEqual(set(saved['materials']), {
            hashlib.sha256(PNG).hexdigest(), hashlib.sha256(PNG + b'2').hexdigest()})

    def test_save_failure_keeps_existing_file_and_cleans_temp(self):
        cli, up, state = make_uploader(self.tmp.name, {})
        old = {'materials': {'old': {'material_id': 'm0', 'audit_status': 3,
                                     'url': 'https://img.example/old.png'}}}
        state.write_text(json.dumps(old), encoding='utf-8')
        up.state = {'materials': {'new': {'material_id': 'm1', 'audit_status': 3,
                                          'url': 'https://img.example/new.png'}}}
        with mock.patch('os.replace', side_effect=OSError('disk full')):
            with self.assertRaises(OSError):
                up._save()
        self.assertEqual(json.loads(state.read_text(encoding='utf-8')), old)
        self.assertEqual([p.name for p in Path(self.tmp.name).iterdir() if p.name.endswith('.tmp')], [])

    def test_unsupported_extension_raises_before_upload(self):
        gif = Path(self.tmp.name) / 'a.gif'
        gif.write_bytes(b'GIF89a')
        cli, up, _ = make_uploader(self.tmp.name, {})
        with self.assertRaises(material_upload.MaterialError):
            up.url_for(gif)
        self.assertEqual(cli.calls, [])


if __name__ == '__main__':
    unittest.main()
