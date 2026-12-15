"""启动自检：python scripts/prep/cli/check_env.py [--base-token T]

只读探测依赖状态，不改任何配置、不登录、不写 Base。
输出 {ok, blocks, warnings, checks}；blocks 非空时非 0 退出，让技能在开跑前停下。
宿主能力（MCP 连接器、豆包 OCR 技能）脚本无法探测，标 unknown 并提示用户首次执行时确认。
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import shutil
import socket
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from cli._common import CliError, read_binding, run  # noqa: E402

TIMEOUT = 20
DOUDIAN_HOST = "fxg.jinritemai.com"


def _run(cmd: list[str]) -> tuple[int, str]:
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


def check_lark_login() -> dict:
    if not shutil.which("lark-cli"):
        return {"name": "lark-cli 登录", "ok": False, "block": "lark-cli 未安装，无法检查登录"}
    code, out = _run(["lark-cli", "api", "GET", "authen/v1/user_info", "--as", "user"])
    if code != 0:
        return {"name": "lark-cli 登录", "ok": False, "block": f"未登录或授权失效，运行 lark-cli auth login: {out[:200]}"}
    return {"name": "lark-cli 登录", "ok": True}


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
        return {"name": "Base 绑定", "ok": False, "block": f"Base 不可访问（{token}）: {out[:200]}"}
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
        return {"name": "抖店域名解析", "ok": True}
    except OSError as exc:
        return {"name": "抖店域名解析", "ok": False, "warn": f"解析失败，B 段可能打不开页面: {exc}"}


def check_host_capabilities() -> dict:
    """MCP / 宿主技能脚本探测不到，交给宿主自报。"""
    return {"name": "宿主能力（Playwright MCP / 豆包 OCR 技能）", "ok": None,
            "detail": "脚本无法探测；首次执行时由宿主确认这两个能力可用"}


def build(args) -> dict:
    checks = [check_lark_cli(), check_lark_login(), check_base(args.base_token), check_openpyxl(),
              check_pillow(), check_network(), check_host_capabilities()]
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
