"""入口脚本共用的薄胶水：路径、配置读取、Store 构造、单行 JSON 输出与错误出口。

业务逻辑都在 core/ingest/base 里；这里只放各入口重复的编排小件。
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
from pathlib import Path
from typing import Any, Callable

SCRIPTS = Path(__file__).resolve().parents[1]
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

from base.runner import BaseError, LarkRunner  # noqa: E402
from base.store import BaseStore, _flt, _link  # noqa: E402
from core import live_catalog  # noqa: E402
from core.ocr_adapter import adapt_ocr  # noqa: E402
from ingest.erp_excel import parse_accessory_text, parse_fabric_text  # noqa: E402
from ingest.folder import (  # noqa: E402
    ARCHIVE_DIR, CLASSIFIED_DIR, CANDIDATE_DIR, COMMON_DIR, FINAL_DIR, IDENTIFY_DIR,
    INTERMEDIATE_DIR, LOG_DIR, RAW_DIR, REVIEW_DIR, WORK_DIR)

ROOT = SCRIPTS.parents[1]
CONFIG = ROOT / "resources" / "config"
SHARED = ROOT / "resources" / "shared"
VISION_LOG = "看图完成"
CATEGORY_KEY = "类目"
# 材质行：ERP 面料/里料成分优先，水洗标 OCR 只做交叉核对（不一致标待确认），人工仍最高
MATERIAL_SOURCES = ["人工", "ERP", "水洗标OCR", "看图", "默认值"]
MATERIAL_KEYS = ("面料材质", "里料材质", "里料材质成分含量")


class CliError(RuntimeError):
    """可预期的失败：原因写 stderr，非 0 退出。"""


def load_config(name: str) -> Any:
    return json.loads((CONFIG / name).read_text(encoding="utf-8"))


CONTRACT = load_config("base-contract.json")
SOURCES = CONTRACT["sources"]


def binding_path() -> Path:
    """本机绑定文件：bootstrap 写入，A 的各脚本与 B 读取。环境变量 ANGE_BINDING_FILE 可改位置（测试用）。"""
    return Path(os.environ.get("ANGE_BINDING_FILE") or Path.home() / ".doudian-listing-prep" / "binding.json")


def atomic_write_text(path: Path, text: str) -> None:
    """原子写文本：同目录唯一临时文件 + os.replace；失败清理临时文件。"""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=path.name + ".", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as f:
            f.write(text)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def read_binding() -> dict:
    path = binding_path()
    try:
        raw = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return {}
    except OSError as exc:
        raise CliError(f"读不到本机绑定文件 {path}：{exc}。请检查权限，或备份后修复/删除该文件") from exc
    try:
        data = json.loads(raw)
    except ValueError as exc:
        raise CliError(f"本机绑定文件 {path} 已损坏（JSON 无效）：{exc}。请检查并备份后修复或删除该文件") from exc
    if not isinstance(data, dict):
        raise CliError(f"本机绑定文件 {path} 格式无效（应为 JSON 对象）。请检查并备份后修复或删除该文件")
    return data


def write_binding(**values) -> None:
    atomic_write_text(binding_path(),
                      json.dumps({**read_binding(), **values}, ensure_ascii=False, indent=2))


BASE_TITLE = "抖店上新资料准备"
TEMPLATE_TITLE = "抖店上新模板"


def find_token(data: Any) -> str | None:
    """在不同返回形状里递归找 base_token / app_token。"""
    if isinstance(data, dict):
        for k in ("base_token", "app_token"):
            if isinstance(data.get(k), str):
                return data[k]
        for v in data.values():
            found = find_token(v)
            if found:
                return found
    if isinstance(data, list):
        return next((t for t in map(find_token, data) if t), None)
    return None


def title_matches(runner: LarkRunner, title: str, warnings: list[str] | None = None) -> list[dict]:
    """按标题精确查找 Base；无匹配返回 []，缺 search:docs 权限记 warning 后返回 []。"""
    try:
        data = runner.run(["base", "+title-resolve", "--title", title])["data"]
    except BaseError as exc:
        msg = str(exc)
        if "no base matched" in msg.lower():
            return []
        if "missing_scope" not in msg and "search:docs" not in msg:
            raise
        if warnings is not None:
            warnings.append("当前登录缺 search:docs:read 权限，无法按标题查找已有 Base；"
                            "已按不存在处理。请用 --base-token 指定，或授予权限后重跑。"
                            "新 Base 的 Base ID 会写进「部署信息」表。")
        return []
    items = data.get("items", [data]) if isinstance(data, dict) else data
    return [i for i in items
            if isinstance(i, dict) and i.get("title", title) == title and find_token(i)]


def _base_entry_token(entry: Any) -> str | None:
    return entry.get("base_token") if isinstance(entry, dict) else entry


def resolve_base_token(explicit: str | None, folder: str | None = None,
                       style_code: str | None = None) -> str:
    """写操作的 Base 解析：显式 > 该款 Base > 上一款 > 旧单 Base > 报错。

    旧 base_token 只在完全没有分款 Base 的旧安装里兜底（bootstrap 无 --style-code 的模式），
    避免分款后写错 Base。
    """
    if explicit:
        return explicit
    data = read_binding()
    bases = data.get("bases") or {}
    active = data.get("active") or {}
    last = data.get("last_batch") or {}
    folder_key = Path(folder).name if folder else None
    if folder_key or style_code:
        # 显式给了款式身份：只认该款自己的 Base，绝不回落到别的款（active/last_batch）
        if folder_key:
            entry = bases.get(folder_key)
            if (_base_entry_token(entry)
                    and (not style_code or not isinstance(entry, dict)
                         or not entry.get("style_code") or entry.get("style_code") == style_code)):
                return _base_entry_token(entry)
        if style_code:
            entry = bases.get(style_code)
            if _base_entry_token(entry):
                return _base_entry_token(entry)
            for entry in bases.values():
                if (isinstance(entry, dict) and entry.get("style_code") == style_code
                        and entry.get("base_token")):
                    return entry["base_token"]
        if not bases and data.get("base_token"):
            return data["base_token"]
        raise CliError("还没有绑定该款的 Base：先运行 "
                       "python scripts/prep/cli/bootstrap.py --style-code <款式编码> --folder <款目录>")
    for key in dict.fromkeys(k for k in (active.get("folder"), active.get("style_code"),
                                         last.get("style_code")) if k):
        token = _base_entry_token(bases.get(key))
        if token:
            return token
    code = active.get("style_code") or last.get("style_code")
    if code:
        for entry in bases.values():
            if isinstance(entry, dict) and entry.get("style_code") == code and entry.get("base_token"):
                return entry["base_token"]
    if last.get("base_token") and bases and (not code or last.get("style_code") == code):
        return last["base_token"]
    if not bases and data.get("base_token"):
        return data["base_token"]
    raise CliError("还没有绑定该款的 Base：先运行 "
                   "python scripts/prep/cli/bootstrap.py --style-code <款式编码> --folder <款目录>")


def current_open_id(exec: Callable | None = None) -> str:
    """当前 lark-cli 登录用户的 open_id（执行运营默认就是登录的人）。"""
    from base.runner import _subprocess_exec
    code, out, err = (exec or _subprocess_exec)(["lark-cli", "api", "GET", "authen/v1/user_info", "--as", "user"])
    try:
        open_id = json.loads(out)["data"]["open_id"] if code == 0 else None
    except (ValueError, KeyError, TypeError):
        open_id = None
    if not open_id:
        raise CliError(f"取不到当前登录用户的 open_id，请用 --operator 指定: {(err or out).strip()[:200]}")
    return open_id


def make_store(base_token: str | None, exec: Callable | None = None,
               folder: str | None = None, style_code: str | None = None) -> BaseStore:
    # 表以名称作 --table-id（与 blueprint.apply_changes 一致）
    base_token = resolve_base_token(base_token, folder=folder, style_code=style_code)
    return BaseStore(LarkRunner(exec), base_token, dict(CONTRACT["tables"]))


def run(fn: Callable[[], dict], code: Callable[[dict], int] = lambda _: 0) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    try:
        result = fn()
    except (CliError, BaseError, ValueError, OSError) as exc:
        print(f"{type(exc).__name__}: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(result, ensure_ascii=False, default=str))
    return code(result)


def read_json_file(path: str) -> Any:
    """读宿主模型的回复文件；容错剥离代码块与首尾解释（同 OCR 解析）。"""
    from core.ocr_adapter import extract_json
    raw = Path(path).read_text(encoding="utf-8")
    try:
        return json.loads(raw)
    except ValueError:
        return extract_json(raw)


def as_text(value: Any) -> Any:
    """Base 的 值 列是文本：多选列表存为 JSON 数组文本。"""
    return json.dumps(value, ensure_ascii=False) if isinstance(value, list) else value


def pct(p: float) -> str:
    return f"{p:g}"


# ---- 材质 ----
def erp_fabric_text(fields: dict) -> str:
    text = fields.get("面料成分") or ""
    lining = fields.get("里料成分")
    if lining:
        text += "\n" + (lining if (":" in lining or "：" in lining) else "里料:" + lining)
    return text


def erp_parts(text: str) -> dict:
    """ERP 面料成分文本 -> 与 OCR 同形的 parts（借 adapt_ocr 的段名映射）。"""
    sections = [{"section": s["section"],
                 "components": [{"chinese": c["name"], "percentage": c["percent"]} for c in s["components"]]}
                for s in parse_fabric_text(text)]
    return adapt_ocr({"sections": sections}, load_config("section-map.json"))


def erp_accessory_text(fields: dict) -> str:
    """ERP 里的辅料/袋里 -> 「牛皮、涤纶、棉」这样的名称列表。"""
    return parse_accessory_text(erp_fabric_text(fields))


def material_rows(parts: list[dict], source: str, evidence: str) -> list[dict]:
    """validate_parts 通过后的 parts -> 面料材质 / 里料材质 / 里料材质成分含量 三类字段行。"""
    rows = []

    def row(key: str, value: str, required: bool = False) -> None:
        rows.append({"字段键": key, "字段名": key, "值": value, "来源": source, "置信度": None,
                     "必填": required, "状态": "已填", "证据": evidence})

    for part in parts:
        comps = part["components"]
        if part["index"] == 1:
            row("面料材质", " ".join(f"{pct(c['percent'])}%{c['name']}" for c in comps), True)
        elif part["index"] == 2:
            row("里料材质", as_text([c["name"] for c in comps]))
            row("里料材质成分含量", " ".join(f"{c['name']}{pct(c['percent'])}%" for c in comps))
    return rows


def parts_signature(parts: list[dict]) -> dict[int, list]:
    return {p["index"]: sorted((c["name"], c["percent"]) for c in p["components"]) for p in parts}


# ---- 类目 / 字段规则（实时接口 + 本地缓存） ----
def _catalog():
    try:
        return live_catalog.get_catalog()
    except live_catalog.LiveError as exc:
        raise CliError(str(exc)) from exc


def _live(fn, *args, **kwargs):
    try:
        return fn(*args, **kwargs)
    except live_catalog.LiveError as exc:
        raise CliError(str(exc)) from exc


def _product_category_path(store: BaseStore, product_rid: str) -> str | None:
    get_product = getattr(store, "get_product", None)
    if not get_product:
        return None
    try:
        product = get_product(product_rid) or {}
    except Exception:
        return None
    raw = product.get("类目")
    if isinstance(raw, str) and ">" in raw:
        return " > ".join(p.strip() for p in raw.split(">") if p.strip())
    return None


def category_path(cid: Any) -> str | None:
    if not cid:
        return None
    return _live(_catalog().path_for, str(cid))


def category_candidates(text: str) -> list[dict]:
    return _live(_catalog().candidates_for, text, load_config("category-hints.json"))


def category_path_for(store: BaseStore, product_rid: str) -> str | None:
    """商品已定类目的完整路径（实时类目树缓存优先，缺时回退商品表「类目」字段）。"""
    cid = (store.read_field_rows(product_rid).get(CATEGORY_KEY) or {}).get("值")
    if not cid:
        return None
    return _live(_catalog().path_for, str(cid).strip()) or _product_category_path(store, product_rid)


def rules_for(store: BaseStore, product_rid: str) -> tuple[str | None, dict | None]:
    """按 类目 字段行（cid）实时读取字段规则；类目未定或无规则返回 (类目名或 None, None)。"""
    cid = (store.read_field_rows(product_rid).get(CATEGORY_KEY) or {}).get("值")
    if not cid:
        return None, None
    catalog = _catalog()
    cid = str(cid).strip()
    path = _live(catalog.path_for, cid) or _product_category_path(store, product_rid)
    name = path.split(" > ")[-1] if path else None
    rules = _live(catalog.rules, cid, path)
    if rules is None:
        return name, None
    rules = dict(rules)
    rules["fields"] = list(rules.get("fields") or []) + load_config("rules-seed.json").get(
        "manual_required_fields", [])  # 全类目必填的人工字段，如 包邮
    return name, rules


def category_row(pick: dict, source: str | None = None) -> dict:
    """类目一律需运营确认：有值也标 待确认。"""
    value = pick.get("value")
    evidence = pick.get("evidence") if value else "候选: " + "；".join(
        f"{c['cid']} {c['path']}" for c in pick.get("candidates") or [])
    return {"字段键": CATEGORY_KEY, "字段名": CATEGORY_KEY, "值": str(value) if value else None,
            "来源": (source or pick.get("source")) if value else None, "置信度": pick.get("confidence"),
            "必填": True, "状态": "待确认", "证据": evidence}


# ---- 只读辅助（store 无公开方法，沿用其内部查询） ----
def find_batch(store: BaseStore, batch_no: str) -> str | None:
    found = store._find("batches", ["批次号", "==", batch_no])
    return found["record_id"] if found else None


def vision_done(store: BaseStore, product_rid: str) -> bool:
    flt = _flt(["关联商品", "intersects", _link(product_rid)], ["流水键", "==", VISION_LOG])
    return bool(store._rows("runs", flt))


def erp_category_text(store: BaseStore, product_rid: str) -> str:
    """类目候选只取 ERP 原始分类（源事实JSON），不读商品表"类目"格（它会被改写成叶子路径）。"""
    facts = json.loads(store.get_product(product_rid).get("源事实JSON") or "{}").get("ERP") or {}
    return str(facts.get("类目") or facts.get("分类") or "")


def category_locked(store: BaseStore, product_rid: str) -> bool:
    """类目行已 已填（运营确认）或来源=人工：脚本不再改。"""
    row = store.read_field_rows(product_rid).get(CATEGORY_KEY) or {}
    return row.get("状态") == "已填" or row.get("来源") == "人工"


def rules_file_for(store: BaseStore, product_rid: str) -> str | None:
    """类目已定时把实时字段规则写入本机缓存并返回文件路径，否则 None。"""
    cid = (store.read_field_rows(product_rid).get(CATEGORY_KEY) or {}).get("值")
    if not cid:
        return None
    catalog = _catalog()
    cid = str(cid).strip()
    path = _live(catalog.path_for, cid) or _product_category_path(store, product_rid)
    return _live(catalog.rules_file, cid, path)


def backfill_required(store: BaseStore, product_rid: str) -> int:
    """类目已定且有规则文件时，为必填却还没有字段行的字段补 缺失 行；不碰已有行，幂等。返回新建行数。"""
    from core.fields import build_field_rows
    _, rules = rules_for(store, product_rid)
    if not rules:
        return 0
    have = store.read_field_rows(product_rid)
    specs = [f for f in rules["fields"] if f.get("required") and f["key"] not in have]
    if not specs:
        return 0
    return store.write_field_rows(product_rid, build_field_rows(specs, {}), SOURCES)["created"]
