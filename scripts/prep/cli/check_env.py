"""启动自检：python scripts/prep/cli/check_env.py [--base-token T]

只读探测依赖状态，不改任何配置、不登录、不写 Base。
输出 {ok, blocks, warnings, checks}；blocks 非空时非 0 退出，让技能在开跑前停下。
宿主能力（豆包 OCR 技能）脚本无法探测，标 unknown 并提示用户首次执行时确认。
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import shutil
import socket
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from cli._common import CliError, read_binding, run  # noqa: E402

TIMEOUT = 20
DOUDIAN_HOST = "fxg.jinritemai.com"
NETWORK_TIMEOUT = 3
DOUDIAN_API_CONFIG = Path(__file__).resolve().parents[3] / "resources" / "config" / "doudian-api.json"


def _run(cmd: list[str]) -> tuple[int, str]:
    exe = shutil.which(cmd[0])  # Windows 下 npm 全局命令是 .cmd
    if exe:
        cmd = [exe, *cmd[1:]]
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=TIMEOUT, encoding="utf-8", errors="replace")
        return p.returncode, (p.stdout or p.stderr or "").strip()
    except (OSError, subprocess.TimeoutExpired) as exc:
        return 1, str(exc)


def check_lark_cli() -> dict:
    exe = shutil.which("lark-cli")
    if not exe:
        return {"name": "lark-cli", "ok": False, "block": "未安装 lark-cli，先按宿主文档安装"}
    code, out = _run(["lark-cli", "--version"])
    if code != 0:
        return {"name": "lark-cli", "ok": False, "block": f"lark-cli 无法执行: {out[:200]}"}
    return {"name": "lark-cli", "ok": True, "detail": out.splitlines()[0] if out else ""}


def _is_user(out: str) -> bool:
    try:
        info = json.loads(out)
    except ValueError:
        return False
    if not isinstance(info, dict) or info.get("ok") is False:
        return False
    if info.get("identity") == "user":
        return True
    identities = info.get("identities")
    return isinstance(identities, dict) and bool(identities.get("user"))


def _is_logged_in_user(out: str) -> bool:
    if _is_user(out):
        return True
    try:
        info = json.loads(out)
    except ValueError:
        return False
    if not isinstance(info, dict) or info.get("ok") is False:
        return False
    data = info.get("data")
    return isinstance(data, dict) and isinstance(data.get("open_id"), str) and bool(data["open_id"].strip())


def check_lark_login() -> dict:
    if not shutil.which("lark-cli"):
        return {"name": "lark-cli 登录", "ok": False, "block": "lark-cli 未安装，无法检查登录"}
    code, out = _run(["lark-cli", "auth", "status", "--json"])
    if code == 0 and _is_logged_in_user(out):
        return {"name": "lark-cli 登录", "ok": True}
    code2, out2 = _run(["lark-cli", "api", "GET", "authen/v1/user_info", "--as", "user"])
    if code2 == 0 and _is_logged_in_user(out2):
        return {"name": "lark-cli 登录", "ok": True}
    detail = (out2 or out).strip()[:200]
    return {"name": "lark-cli 登录", "ok": False,
            "block": f"未以用户身份登录或授权失效，请运行 lark-cli auth login: {detail}"}


def check_base(token: str | None) -> dict:
    binding = read_binding()
    if not token:
        bases = binding.get("bases") or {}
        entry = next((e for e in bases.values() if (e.get("base_token") if isinstance(e, dict) else e)), None)
        token = ((entry.get("base_token") if isinstance(entry, dict) else entry)
                 or (binding.get("template_base") or {}).get("base_token"))
    if not token:
        return {"name": "Base 绑定", "ok": None,
                "warn": "还没有商品 Base，首次运行会先建模板和该款 Base；如需指定用 --base-token"}
    code, out = _run(["lark-cli", "base", "+table-list", "--base-token", token])
    if code != 0:
        return {"name": "Base 绑定", "ok": False,
                "warn": f"Base 不可访问（{token}）: {out[:200]}；"
                        "请检查本机绑定、Base 权限或网络，或用 --base-token 指定正确的 Base"}
    return {"name": "Base 绑定", "ok": True, "detail": token}


def check_pillow() -> dict:
    if importlib.util.find_spec("PIL") is None:
        return {"name": "Pillow", "ok": False, "warn": "缺 Pillow，看图直接用原片，可能超时；安装后重跑"}
    return {"name": "Pillow", "ok": True}


def check_openpyxl() -> dict:
    if importlib.util.find_spec("openpyxl") is None:
        return {"name": "openpyxl", "ok": False, "block": "缺 openpyxl，无法读 ERP xlsx"}
    return {"name": "openpyxl", "ok": True}


def check_network() -> dict:
    try:
        socket.getaddrinfo(DOUDIAN_HOST, 443)
    except OSError as exc:
        return {"name": "抖店域名解析", "ok": False, "warn": f"解析失败，B 段 API 可能失败: {exc}"}
    try:
        with socket.create_connection((DOUDIAN_HOST, 443), timeout=NETWORK_TIMEOUT):
            pass
    except OSError as exc:
        return {"name": "抖店域名解析", "ok": False,
                "warn": f"域名可解析但无法连接 {DOUDIAN_HOST}:443，网络可能不可用，B 段 API 可能失败: {exc}"}
    return {"name": "抖店域名解析", "ok": True}


def _is_expired(expires_at):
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
    return moment <= datetime.now(timezone.utc)


def check_doudian_cli() -> list[dict]:
    exe = shutil.which("doudian-open-cli")
    if not exe:
        return [{"name": "doudian-open-cli", "ok": False,
                 "block": "未安装 doudian-open-cli（npm i -g @bytedance/doudian-open-cli），B 段 API 无法执行"}]
    code, out = _run(["doudian-open-cli", "--version"])
    if code != 0:
        return [{"name": "doudian-open-cli", "ok": False, "block": f"doudian-open-cli 无法执行: {out[:200]}"}]
    checks = [{"name": "doudian-open-cli", "ok": True, "detail": out.splitlines()[0] if out else ""}]
    code, out = _run(["doudian-open-cli", "auth", "status", "--output", "json"])
    status, identity = {}, {}
    if code == 0:
        try:
            status = json.loads(out) or {}
        except ValueError:
            status = {}
        if isinstance(status, dict) and isinstance(status.get("identity"), dict):
            identity = status["identity"]
    data = status.get("data") if isinstance(status.get("data"), dict) else {}
    authenticated = bool(data.get("authenticated")) or identity.get("kind") in ("authorized", "generic")
    if _is_expired(identity.get("expires_at")):
        authenticated = False
    if code != 0 or not authenticated:
        checks.append({"name": "抖店开放平台授权", "ok": False,
                       "warn": "抖店开放平台凭据未配置或已过期：运行 python scripts/draft/setup_credentials.py"
                               "（或在技能目录双击 配置抖店凭据.bat），在弹出的本机页面填写凭据"})
    else:
        detail = f"kind={identity.get('kind', '')}"
        if identity.get("expires_at"):
            detail += f" expires_at={identity['expires_at']}"
        checks.append({"name": "抖店开放平台授权", "ok": True, "detail": detail})
    return checks


def check_host_capabilities() -> dict:
    """豆包 OCR 技能脚本探测不到，交给宿主自报。"""
    return {"name": "宿主能力（豆包 OCR 技能，A 段看图）", "ok": None,
            "detail": "脚本无法探测；首次执行时由宿主确认该能力可用"}


def check_doudian_api_config() -> list[dict]:
    try:
        data = json.loads(DOUDIAN_API_CONFIG.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = {}
    if not isinstance(data, dict):
        data = {}
    checks = []
    mobile = data.get("mobile")
    if not isinstance(mobile, str) or not mobile.strip():
        checks.append({"name": "抖店客服电话配置", "ok": False,
                       "warn": "resources/config/doudian-api.json 的 mobile（客服电话）为空；"
                               "建草稿前请配置客服电话，否则 B 段会阻塞"})
    freight = data.get("freight_template_id")
    if freight is None or (isinstance(freight, str) and not freight.strip()):
        checks.append({"name": "抖店运费模板配置", "ok": False,
                       "warn": "resources/config/doudian-api.json 的 freight_template_id 为空；"
                               "不包邮款需要配置运费模板（包邮款不受影响）"})
    return checks


def build(args) -> dict:
    checks = [check_lark_cli(), check_lark_login(), check_base(args.base_token), check_openpyxl(),
              check_pillow(), check_network(), *check_doudian_cli(), check_host_capabilities(),
              *check_doudian_api_config()]
    blocks = [c["block"] for c in checks if c.get("block")]
    warnings = [c["warn"] for c in checks if c.get("warn")]
    return {"ok": not blocks, "blocks": blocks, "warnings": warnings, "checks": checks}


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="启动自检")
    p.add_argument("--base-token", help="可省：默认读本机绑定")
    args = p.parse_args(argv)

    def code(result: dict) -> int:
        if result["ok"]:
            return 0
        print("阻塞: " + "；".join(result["blocks"]), file=sys.stderr)
        return 2

    return run(lambda: build(args), code)


if __name__ == "__main__":
    sys.exit(main())
