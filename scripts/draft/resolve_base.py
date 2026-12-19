#!/usr/bin/env python3
"""打印该款 Base：python scripts/resolve_base.py [--style-code C] [--folder F]
  ->  {"base_token": "...", "base_url": "...", "source": "product|last_batch|legacy",
       "style_code": "...", "folder": "...", "last_batch": {...} | null}

读 ~/.doudian-listing-prep/binding.json（环境变量 ANGE_BINDING_FILE 可改位置）。
旧 base_token 只在没有任何该款线索时兜底，输出 source=legacy。
"""
import json
import os
import sys
from pathlib import Path


def _entry_token(entry):
    return entry.get("base_token") if isinstance(entry, dict) else entry


def _resolve(data, explicit, style_code, folder):
    if explicit:
        return explicit, "explicit", None
    bases = data.get("bases") or {}
    active = data.get("active") or {}
    last = data.get("last_batch") or {}
    key = Path(folder).name if folder else None
    if key or style_code:
        # 显式给了款式身份：只认该款自己的 Base，不回落到别的款
        if key:
            entry = bases.get(key)
            token = _entry_token(entry)
            if token and (not style_code or not isinstance(entry, dict)
                          or not entry.get("style_code") or entry.get("style_code") == style_code):
                return token, "product", entry.get("base_url") if isinstance(entry, dict) else None
        if style_code:
            entry = bases.get(style_code)
            if _entry_token(entry):
                return (_entry_token(entry), "product",
                        entry.get("base_url") if isinstance(entry, dict) else None)
            for entry in bases.values():
                if isinstance(entry, dict) and entry.get("style_code") == style_code and entry.get("base_token"):
                    return entry["base_token"], "product", entry.get("base_url")
        if not bases and data.get("base_token"):
            return data["base_token"], "legacy", data.get("base_url")
        return None, None, None
    for k in dict.fromkeys(x for x in (active.get("folder"), active.get("style_code"),
                                       last.get("style_code")) if x):
        token = _entry_token(bases.get(k))
        if token:
            entry = bases.get(k) if isinstance(bases.get(k), dict) else {}
            return token, "product", entry.get("base_url")
    code = active.get("style_code") or last.get("style_code")
    if code:
        for entry in bases.values():
            if isinstance(entry, dict) and entry.get("style_code") == code and entry.get("base_token"):
                return entry["base_token"], "product", entry.get("base_url")
    if last.get("base_token") and bases and (not code or last.get("style_code") == code):
        return last["base_token"], "last_batch", None
    if not bases and data.get("base_token"):
        return data["base_token"], "legacy", data.get("base_url")
    return None, None, None


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    args = sys.argv[1:]
    explicit = style_code = folder = None
    i = 0
    while i < len(args):
        if args[i] == "--base-token" and i + 1 < len(args):
            explicit = args[i + 1]; i += 2
        elif args[i] == "--style-code" and i + 1 < len(args):
            style_code = args[i + 1]; i += 2
        elif args[i] == "--folder" and i + 1 < len(args):
            folder = args[i + 1]; i += 2
        else:
            i += 1
    path = Path(os.environ.get("ANGE_BINDING_FILE") or Path.home() / ".doudian-listing-prep" / "binding.json")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        print("没有找到 Base 绑定：请先运行 doudian-listing-api 的 scripts/prep/cli/bootstrap.py --style-code <款式编码> --folder <款目录>",
              file=sys.stderr)
        return 1
    token, source, entry_url = _resolve(data, explicit, style_code, folder)
    if not token:
        print("没有找到该款的 Base：请先运行 scripts/prep/cli/bootstrap.py --style-code <款式编码> --folder <款目录>",
              file=sys.stderr)
        return 1
    print(json.dumps({"base_token": token,
                      "base_url": entry_url or data.get("base_url"),
                      "style_code": style_code or (data.get("last_batch") or {}).get("style_code"),
                      "folder": folder or (data.get("last_batch") or {}).get("folder"),
                      "source": source,
                      "title": data.get("title"),
                      "last_batch": data.get("last_batch")}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
