#!/usr/bin/env python3
"""启动自检里抖店 CLI 凭据过期判断、抖店 API 配置提醒，以及 Base/登录/网络检查。"""
import contextlib
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from cli import check_env


def _auth_checks(identity):
    status = json.dumps({'ok': True, 'identity': identity})
    with mock.patch.object(check_env.shutil, 'which', return_value='doudian-open-cli'):
        with mock.patch.object(check_env, '_run', side_effect=[(0, '1.0.2'), (0, status)]):
            return check_env.check_doudian_cli()


def _api_config_checks(config):
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / 'doudian-api.json'
        path.write_text(json.dumps(config, ensure_ascii=False), encoding='utf-8')
        with mock.patch.object(check_env, 'DOUDIAN_API_CONFIG', path):
            return check_env.check_doudian_api_config()


class DoudianCliCheckTest(unittest.TestCase):
    def test_expired_authorization_warns(self):
        checks = _auth_checks({'kind': 'authorized', 'expires_at': '2020-01-01T00:00:00Z'})
        auth = next(c for c in checks if c['name'] == '抖店开放平台授权')
        self.assertFalse(auth['ok'])
        self.assertIn('过期', auth['warn'])

    def test_future_authorization_ok(self):
        checks = _auth_checks({'kind': 'authorized', 'expires_at': '2099-01-01T00:00:00Z'})
        auth = next(c for c in checks if c['name'] == '抖店开放平台授权')
        self.assertTrue(auth['ok'])

    def test_missing_mobile_and_freight_template_warn_not_block(self):
        checks = _api_config_checks({'mobile': '', 'freight_template_id': None})
        self.assertTrue(all('block' not in c for c in checks))
        warnings = '；'.join(c['warn'] for c in checks)
        self.assertIn('mobile', warnings)
        self.assertIn('客服电话', warnings)
        self.assertIn('resources/config/doudian-api.json', warnings)
        self.assertIn('freight_template_id', warnings)
        self.assertIn('不包邮', warnings)

    def test_configured_mobile_and_freight_template_no_warnings(self):
        checks = _api_config_checks({'mobile': '40012345', 'freight_template_id': 123})
        self.assertEqual(checks, [])

    def test_partial_config_only_warns_missing_item(self):
        checks = _api_config_checks({'mobile': '40012345', 'freight_template_id': None})
        self.assertEqual(len(checks), 1)
        self.assertIn('freight_template_id', checks[0]['warn'])
        checks = _api_config_checks({'mobile': '  ', 'freight_template_id': 123})
        self.assertEqual(len(checks), 1)
        self.assertIn('mobile', checks[0]['warn'])


class CheckBaseTest(unittest.TestCase):
    def test_bound_base_unreachable_is_warning_not_block(self):
        binding = {"bases": {"wt1": {"base_token": "bas_dead"}}}
        long_out = "permission denied " + "x" * 400
        with mock.patch.object(check_env, "read_binding", return_value=binding), \
             mock.patch.object(check_env, "_run", return_value=(1, long_out)):
            check = check_env.check_base(None)
        self.assertEqual(check["name"], "Base 绑定")
        self.assertFalse(check["ok"])
        self.assertNotIn("block", check)
        warn = check["warn"]
        self.assertIn("bas_dead", warn)
        self.assertIn("permission denied", warn)
        self.assertIn("--base-token", warn)
        self.assertIn("权限", warn)
        self.assertIn("网络", warn)
        self.assertNotIn("x" * 250, warn)

    def test_build_has_no_blocks_when_bound_base_unreachable(self):
        binding = {"bases": {"wt1": {"base_token": "bas_dead"}}}

        def run_cmd(cmd):
            if cmd[:2] == ["lark-cli", "--version"]:
                return 0, "lark-cli 1.0"
            if cmd[:3] == ["lark-cli", "auth", "status"]:
                return 0, json.dumps({"ok": True, "identity": "user"})
            if cmd[:3] == ["lark-cli", "base", "+table-list"]:
                return 1, "permission denied"
            if cmd[:2] == ["doudian-open-cli", "--version"]:
                return 0, "doudian-open-cli 1.0"
            if cmd[:3] == ["doudian-open-cli", "auth", "status"]:
                return 0, json.dumps({"ok": True, "data": {"authenticated": True},
                                      "identity": {"kind": "authorized"}})
            return 1, "unexpected " + " ".join(cmd)

        with mock.patch.object(check_env, "read_binding", return_value=binding), \
             mock.patch.object(check_env, "_run", side_effect=run_cmd), \
             mock.patch.object(check_env.shutil, "which", return_value="tool"), \
             mock.patch.object(check_env.socket, "getaddrinfo", return_value=[]), \
             mock.patch.object(check_env.socket, "create_connection", return_value=mock.MagicMock()):
            result = check_env.build(mock.Mock(base_token=None))
        self.assertEqual(result["blocks"], [])
        self.assertTrue(result["ok"])
        base = next(c for c in result["checks"] if c["name"] == "Base 绑定")
        self.assertNotIn("block", base)
        self.assertIn("warn", base)

    def test_corrupt_binding_exits_cleanly(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "binding.json"
            path.write_text("{bad", encoding="utf-8")
            with mock.patch.dict(os.environ, {"ANGE_BINDING_FILE": str(path)}), \
                 mock.patch.object(check_env, "check_lark_cli", return_value={"name": "lark-cli", "ok": True}), \
                 mock.patch.object(check_env, "check_lark_login", return_value={"name": "lark-cli 登录", "ok": True}):
                out, err = io.StringIO(), io.StringIO()
                with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                    code = check_env.main(["--base-token", "bas_x"])
            self.assertEqual(code, 1)
            self.assertNotIn("Traceback", err.getvalue())
            self.assertIn(str(path), err.getvalue())


class LarkLoginCheckTest(unittest.TestCase):
    def _check(self, responses):
        with mock.patch.object(check_env.shutil, "which", return_value="lark-cli"), \
             mock.patch.object(check_env, "_run", side_effect=responses) as run:
            return check_env.check_lark_login(), run

    def test_auth_status_user_is_ok(self):
        check, run = self._check([(0, json.dumps({"ok": True, "identity": "user"}))])
        self.assertTrue(check["ok"])
        self.assertNotIn("block", check)
        self.assertEqual(run.call_count, 1)

    def test_auth_status_exit_zero_but_not_user_blocks(self):
        bot = json.dumps({"ok": True, "identity": "bot"})
        check, _ = self._check([(0, bot), (0, bot)])
        self.assertFalse(check["ok"])
        self.assertIn("block", check)
        self.assertIn("用户", check["block"])

    def test_exit_zero_with_invalid_json_blocks(self):
        check, _ = self._check([(0, "not json"), (0, "{bad")])
        self.assertFalse(check["ok"])
        self.assertIn("block", check)

    def test_user_info_without_open_id_blocks(self):
        check, _ = self._check([(1, "unknown command"), (0, json.dumps({"ok": True, "data": {}}))])
        self.assertFalse(check["ok"])
        self.assertIn("block", check)

    def test_fallback_user_info_with_open_id_is_ok(self):
        check, run = self._check([(1, "unknown command"),
                                  (0, json.dumps({"ok": True, "data": {"open_id": "ou_me"}}))])
        self.assertTrue(check["ok"])
        self.assertNotIn("block", check)
        self.assertEqual(run.call_count, 2)

    def test_auth_status_non_user_falls_back_to_valid_user_info(self):
        check, _ = self._check([(0, json.dumps({"ok": True, "identity": "bot"})),
                                (0, json.dumps({"ok": True, "data": {"open_id": "ou_me"}}))])
        self.assertTrue(check["ok"])
        self.assertNotIn("block", check)


class NetworkCheckTest(unittest.TestCase):
    def test_dns_failure_warns_not_blocks(self):
        with mock.patch.object(check_env.socket, "getaddrinfo", side_effect=OSError("dns down")), \
             mock.patch.object(check_env.socket, "create_connection") as connect:
            check = check_env.check_network()
        connect.assert_not_called()
        self.assertFalse(check["ok"])
        self.assertNotIn("block", check)
        self.assertIn("dns down", check["warn"])

    def test_tcp_failure_warns_not_blocks(self):
        with mock.patch.object(check_env.socket, "getaddrinfo", return_value=[]), \
             mock.patch.object(check_env.socket, "create_connection",
                               side_effect=OSError("timed out")) as connect:
            check = check_env.check_network()
        self.assertFalse(check["ok"])
        self.assertNotIn("block", check)
        self.assertIn("网络", check["warn"])
        self.assertIn("timed out", check["warn"])
        args, kwargs = connect.call_args
        self.assertEqual(args[0], (check_env.DOUDIAN_HOST, 443))
        self.assertGreater(kwargs.get("timeout", 0), 0)
        self.assertLessEqual(kwargs.get("timeout", 0), 5)

    def test_dns_and_tcp_success_ok(self):
        with mock.patch.object(check_env.socket, "getaddrinfo", return_value=[]), \
             mock.patch.object(check_env.socket, "create_connection", return_value=mock.MagicMock()):
            check = check_env.check_network()
        self.assertTrue(check["ok"])


if __name__ == '__main__':
    unittest.main()
