"""lark-cli 执行器：统一身份与输出格式，失败即抛 BaseError。"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import uuid
from typing import Callable

PAYLOAD_DIR = ".lark_payload"  # 相对 cwd
PAYLOAD_FLAGS = ("--json", "--fields")  # 这些参数的字面量值改走 @file
MAX_BATCH = 200 # 单次 +record-batch-create / +record-batch-update 的记录上限


class BaseError(RuntimeError):
    pass


def items(result: dict) -> list[dict]:
    """列表类命令的条目：真机为 tables/fields/views，未核对命令与 FakeLark 用 items。"""
    data = (result or {}).get("data") or {}
    for key in ("items", "tables", "fields", "views", "records", "workflows"):
        value = data.get(key)
        if isinstance(value, list):
            return value
    return []


def _subprocess_exec(argv: list[str]) -> tuple[int, str, str]:
    exe = shutil.which(argv[0])  # Windows 下 lark-cli 常为 .cmd
    if exe:
        argv = [exe, *argv[1:]]
    p = subprocess.run(argv, capture_output=True, text=True, encoding="utf-8")
    return p.returncode, p.stdout, p.stderr


class LarkRunner:
    def __init__(self, exec: Callable[[list[str]], tuple[int, str, str]] | None = None):
        self._exec = exec or _subprocess_exec

    def run(self, args: list[str]) -> dict:
        args = list(args)
        tmp_paths: list[str] = []
        # 大 payload 走 @file（lark-cli 只接受 cwd 下的相对路径，故放在 cwd 的隐藏子目录）
        for flag in PAYLOAD_FLAGS:
            if flag in args and args.index(flag) + 1 < len(args):
                i = args.index(flag) + 1
                if not args[i].startswith("@"):
                    os.makedirs(PAYLOAD_DIR, exist_ok=True)
                    path = f"{PAYLOAD_DIR}/{uuid.uuid4().hex}.json"
                    with open(path, "w", encoding="utf-8") as f:
                        f.write(args[i])
                    args[i] = "@" + path
                    tmp_paths.append(path)
        try:
            code, out, err = self._exec(["lark-cli", *args, "--as", "user", "--format", "json"])
        finally:
            for path in tmp_paths:
                os.remove(path)
            if tmp_paths:
                try:
                    os.rmdir(PAYLOAD_DIR)  # 仅在为空时删除
                except OSError:
                    pass
        if code != 0:
            raise BaseError(f"lark-cli 退出码 {code}: {(err or out).strip()}")
        try:
            result = json.loads(out)
        except json.JSONDecodeError as exc:
            raise BaseError(f"lark-cli 输出不是 JSON: {out[:200]}") from exc
        if not isinstance(result, dict) or result.get("ok") is not True:
            raise BaseError(f"lark-cli 返回失败: {out[:500]}")
        return result
