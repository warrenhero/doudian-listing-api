"""A 段实时类目目录：通过开放平台接口读取类目树/属性/规格规则，并做本地缓存减少调用。

缓存目录默认 ``~/.doudian-listing-prep/cache``，可用环境变量 ``ANGE_CACHE_DIR`` 覆盖；
TTL 默认：类目树 7 天、类目属性/规格规则 24 小时，可分别用 ``ANGE_TREE_TTL`` / ``ANGE_LIVE_TTL`` 覆盖。
"""
from __future__ import annotations

import copy
import json
import os
import sys
import threading
import time
import uuid
from contextlib import contextmanager
from pathlib import Path

_DRAFT = Path(__file__).resolve().parents[2] / "draft"
if str(_DRAFT) not in sys.path:
    sys.path.insert(0, str(_DRAFT))

from doudian_cli import CliError as DoudianCliError, DoudianCli  # noqa: E402

ROOT = Path(__file__).resolve().parents[3]
CONFIG = ROOT / "resources" / "config"
DEFAULT_TTL = 86400
DEFAULT_TREE_TTL = 7 * 86400
LOCK_FILE_NAME = ".cache.lock"
DEFAULT_LOCK_TIMEOUT = 5.0
DEFAULT_LOCK_STALE = 60.0
TYPE_MAP = {"select": "select", "multi_select": "select", "search": "select",
            "text": "text", "measure": "text", "multi_value_measure": "composition"}


class LiveError(RuntimeError):
    """开放平台类目数据读取/解析失败。"""


def cache_root() -> Path:
    raw = os.environ.get("ANGE_CACHE_DIR")
    return Path(raw) if raw else Path.home() / ".doudian-listing-prep" / "cache"


def _env_ttl(name: str, default: float) -> float:
    try:
        value = float(os.environ.get(name, ""))
    except ValueError:
        return default
    return value if value > 0 else default


def _read_json(path: Path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return copy.deepcopy(default)


def _write_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.name}.{os.getpid()}.{threading.get_ident()}.{uuid.uuid4().hex}.tmp")
    try:
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(tmp, path)
    except BaseException:
        try:
            tmp.unlink()
        except OSError:
            pass
        raise


def _merge_cache_doc(disk, memory) -> dict:
    merged = copy.deepcopy(disk) if isinstance(disk, dict) else {}
    if not isinstance(memory, dict):
        return merged
    for key, value in memory.items():
        existing = merged.get(key)
        if isinstance(value, dict) and isinstance(existing, dict):
            combined = copy.deepcopy(existing)
            combined.update(copy.deepcopy(value))
            merged[key] = combined
        else:
            merged[key] = copy.deepcopy(value)
    return merged


def _norm_path(text) -> str:
    return " > ".join(part.strip() for part in str(text or "").split(">") if part.strip())


def _properties(schema) -> list[dict]:
    data = schema.get("data") if isinstance(schema, dict) else None
    if not isinstance(data, list):
        raise LiveError("getCatePropertyV2 返回结构异常：缺少属性列表")
    return data


def _composition(prop: dict) -> list[dict]:
    out = []
    for tmpl in prop.get("measure_templates") or []:
        modules = []
        for mod in tmpl.get("value_modules") or []:
            modules.append({
                "input_type": mod.get("input_type"),
                "required": bool(mod.get("required", True)),
                "options": [v.get("value_name") for v in mod.get("values") or []
                            if v.get("value_name") is not None],
                "unit_options": [{"label": u.get("unit_name"), "value": u.get("unit_id")}
                                 for u in mod.get("units") or []],
            })
        out.append({"name": prop.get("property_name"), "modules": modules})
    return out


def rules_from_schema(schema, klass_map: dict, category_name: str = "") -> dict:
    """把 getCatePropertyV2 的实时属性转成 A 段字段规则（字段名/控件/必填/选项/klass）。"""
    fields = []
    for prop in _properties(schema):
        if not isinstance(prop, dict) or not prop.get("property_name"):
            raise LiveError("getCatePropertyV2 返回结构异常：属性缺少 property_name")
        name = prop["property_name"]
        raw_type = prop.get("type")
        kind = TYPE_MAP.get(raw_type, "text")
        item = {
            "key": name,
            "label": name,
            "id": str(prop.get("property_id", "")),
            "type": kind,
            "required": bool(prop.get("required")),
            "allow_custom": str(prop.get("diy_type")) == "1",
            "klass": int(klass_map.get(name, 0)),
        }
        if kind == "composition":
            item["composition"] = _composition(prop)
        if raw_type == "multi_select":
            item["multi"] = True
        if kind == "select":
            options = list(dict.fromkeys(
                o["name"] for o in prop.get("options") or []
                if isinstance(o, dict) and o.get("name") not in (None, "")))
            if options:
                item["options"] = options
        fields.append(item)
    return {"category": category_name or "", "rules_version": "live-1", "fields": fields}


def color_capability_from_rule(rule) -> dict | None:
    spec_rule = (rule or {}).get("product_spec_rule") or {}
    if not isinstance(spec_rule, dict):
        spec_rule = {}
    details = spec_rule.get("required_spec_details") or []
    dim = next((d for d in details if isinstance(d, dict)
                and "颜色" in str(d.get("sell_property_name") or "")), None)
    if dim is None:
        return None
    options = {str(v["sell_property_value_name"])
               for v in dim.get("property_values") or []
               if isinstance(v, dict) and v.get("sell_property_value_name") not in (None, "")}
    # 平台在 product_spec_rule.support_property_diy 返回类目级「允许新增规格值」开关
    disable_add = not bool(spec_rule.get("support_property_diy", True))
    return {"options": options, "allow_custom": bool(dim.get("support_diy")), "disable_add": disable_add}


class LiveCatalog:
    def __init__(self, cli=None, cache_dir=None, *, ttl=None, tree_ttl=None, schema_ttl=None,
                 rule_ttl=None, clock=None, lock_timeout=None, lock_stale=None):
        self.cli = cli
        self.cache_dir = Path(cache_dir) if cache_dir else cache_root()
        base = float(ttl) if ttl is not None else _env_ttl("ANGE_LIVE_TTL", DEFAULT_TTL)
        self.tree_ttl = float(tree_ttl) if tree_ttl is not None else _env_ttl("ANGE_TREE_TTL", DEFAULT_TREE_TTL)
        self.schema_ttl = float(schema_ttl) if schema_ttl is not None else base
        self.rule_ttl = float(rule_ttl) if rule_ttl is not None else base
        self.clock = clock or time.time
        self.lock_timeout = float(lock_timeout) if lock_timeout is not None else DEFAULT_LOCK_TIMEOUT
        self.lock_stale = float(lock_stale) if lock_stale is not None else DEFAULT_LOCK_STALE
        self._tree_path = self.cache_dir / "category-tree.json"
        self._schema_path = self.cache_dir / "category-schema.json"
        self._rule_path = self.cache_dir / "category-rules.json"
        self._tree = None
        self._schema_doc = None
        self._rule_doc = None
        self._klass = None
        self._mem = {}

    # ---- API ----
    def _call(self, method: str, path: str, data: dict):
        try:
            return (self.cli or DoudianCli()).api(method, path, data)
        except DoudianCliError as exc:
            msg = str(exc).strip().splitlines()[0][:400] if str(exc).strip() else type(exc).__name__
            if getattr(exc, "exit_code", None) == 3:
                msg += "；请先运行 python scripts/draft/setup_credentials.py 配置抖店开放平台凭据"
            raise LiveError(f"读取平台类目数据失败：{msg}") from exc

    def _lock_is_stale(self, lock_path: Path) -> bool:
        try:
            age = time.time() - lock_path.stat().st_mtime
        except OSError:
            return False
        return age > self.lock_stale

    @contextmanager
    def _cache_lock(self):
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        lock_path = self.cache_dir / LOCK_FILE_NAME
        deadline = time.monotonic() + self.lock_timeout
        while True:
            try:
                fd = os.open(str(lock_path), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            except FileExistsError:
                if self._lock_is_stale(lock_path):
                    try:
                        lock_path.unlink()
                        continue
                    except OSError:
                        pass
                if time.monotonic() >= deadline:
                    raise LiveError(f"等待缓存锁超时：{lock_path}")
                time.sleep(0.05)
                continue
            except OSError as exc:
                raise LiveError(f"无法创建缓存锁：{lock_path}（{exc}）") from exc
            try:
                os.write(fd, f"{os.getpid()} {threading.get_ident()}\n".encode("ascii"))
            except OSError:
                pass
            finally:
                os.close(fd)
            break
        try:
            yield
        finally:
            try:
                lock_path.unlink()
            except FileNotFoundError:
                pass
            except OSError:
                pass

    # ---- 类目树 ----
    def _tree_data(self) -> dict:
        if self._tree is None:
            data = _read_json(self._tree_path, {})
            if not isinstance(data, dict):
                data = {}
            if not isinstance(data.get("nodes"), dict):
                data["nodes"] = {}
            if not isinstance(data.get("paths"), dict):
                data["paths"] = {}
            self._tree = data
        return self._tree

    def _save_tree(self) -> None:
        with self._cache_lock():
            disk = _read_json(self._tree_path, {})
            merged = _merge_cache_doc(disk, self._tree_data())
            _write_json(self._tree_path, merged)
            self._tree = merged

    @staticmethod
    def _category_list(data, cid) -> list[dict]:
        if isinstance(data, dict):
            for key in ("category_list", "list", "data"):
                if isinstance(data.get(key), list):
                    data = data[key]
                    break
        if not isinstance(data, list):
            raise LiveError(f"getShopCategory 返回结构异常（cid={cid}）：缺少类目列表")
        out = []
        for node in data:
            if not isinstance(node, dict) or node.get("id") in (None, "") or not node.get("name"):
                continue
            if node.get("enable") is False:
                continue
            out.append({"id": int(node["id"]), "name": str(node["name"]),
                        "is_leaf": bool(node.get("is_leaf"))})
        return out

    def _children(self, cid: int) -> list[dict]:
        tree = self._tree_data()
        entry = tree["nodes"].get(str(cid))
        now = self.clock()
        if isinstance(entry, dict) and now - float(entry.get("fetched_at") or 0) < self.tree_ttl:
            return entry.get("items") or []
        data = self._call("POST", "/shop/getShopCategory", {"cid": int(cid)})
        items = self._category_list(data, cid)
        tree["nodes"][str(cid)] = {"fetched_at": now, "items": items}
        self._save_tree()
        return items

    def _remember_path(self, cid: int, parts: list[str]) -> None:
        tree = self._tree_data()
        tree["paths"][str(cid)] = {"fetched_at": self.clock(), "path": list(parts)}
        self._save_tree()

    def resolve_path(self, path) -> int | None:
        parts = [p.strip() for p in str(path or "").split(">") if p.strip()]
        if not parts:
            return None
        cid = 0
        for index, name in enumerate(parts):
            hits = [n for n in self._children(cid) if n["name"] == name]
            if len(hits) != 1:
                return None
            node = hits[0]
            if index == len(parts) - 1:
                if not node["is_leaf"]:
                    return None
                cid = node["id"]
                self._remember_path(cid, parts)
                return cid
            if node["is_leaf"]:
                return None
            cid = node["id"]
        return None

    def _cached_path_search(self, target: str) -> list[str] | None:
        nodes = self._tree_data()["nodes"]

        def walk(parent: int, prefix: list[str], seen: set) -> list[str] | None:
            if parent in seen:
                return None
            seen.add(parent)
            entry = nodes.get(str(parent))
            if not isinstance(entry, dict):
                return None
            for item in entry.get("items") or []:
                path = prefix + [item["name"]]
                if str(item["id"]) == target:
                    return path
                if not item.get("is_leaf"):
                    found = walk(int(item["id"]), path, seen)
                    if found:
                        return found
            return None

        return walk(0, [], set())

    def path_for(self, cid) -> str | None:
        key = str(cid)
        tree = self._tree_data()
        entry = tree["paths"].get(key)
        now = self.clock()
        if isinstance(entry, dict) and isinstance(entry.get("path"), list):
            if now - float(entry.get("fetched_at") or 0) < self.tree_ttl:
                return " > ".join(entry["path"])
        found = self._cached_path_search(key)
        if found:
            self._remember_path(int(cid), found)
            return " > ".join(found)
        return None

    def candidates_for(self, text: str, hints: dict) -> list[dict]:
        raw = str(text or "").strip()
        if ">" in raw:
            paths = [raw]
        else:
            value = (hints or {}).get(raw)
            if isinstance(value, str):
                paths = [value]
            elif isinstance(value, list):
                paths = [p for p in value if isinstance(p, str)]
            else:
                paths = []
        out = []
        for path in paths:
            cid = self.resolve_path(path)
            if cid is not None:
                out.append({"cid": cid, "path": _norm_path(path)})
        return out

    # ---- 属性与规则 ----
    def _schema_data(self) -> dict:
        if self._schema_doc is None:
            data = _read_json(self._schema_path, {})
            if not isinstance(data, dict) or not isinstance(data.get("items"), dict):
                data = {"items": {}}
            self._schema_doc = data
        return self._schema_doc

    def _save_schema(self) -> None:
        with self._cache_lock():
            disk = _read_json(self._schema_path, {})
            merged = _merge_cache_doc(disk, self._schema_data())
            _write_json(self._schema_path, merged)
            self._schema_doc = merged

    def schema(self, cid) -> dict:
        key = str(cid)
        now = self.clock()
        doc = self._schema_data()
        entry = doc["items"].get(key)
        if isinstance(entry, dict) and isinstance(entry.get("schema"), dict):
            if now - float(entry.get("fetched_at") or 0) < self.schema_ttl:
                return entry["schema"]
        mem_key = ("schema", key)
        cached = self._mem.get(mem_key)
        if cached and cached[0] == now:
            return cached[1]
        schema = self._call("POST", "/product/getCatePropertyV2", {"category_leaf_id": int(cid)})
        _properties(schema)
        doc["items"][key] = {"fetched_at": now, "schema": schema}
        self._save_schema()
        self._mem[mem_key] = (now, schema)
        return schema

    def _klass_map(self) -> dict:
        if self._klass is None:
            data = _read_json(CONFIG / "attribute-klass.json", {})
            self._klass = data if isinstance(data, dict) else {}
        return self._klass

    def rules(self, cid, path=None) -> dict:
        key = str(cid)
        now = self.clock()
        schema_entry = self._schema_data()["items"].get(key)
        fetched_at = schema_entry.get("fetched_at") if isinstance(schema_entry, dict) else None
        resolved_path = path or self.path_for(cid)
        name = resolved_path.split(" > ")[-1] if resolved_path else str(cid)
        mem_key = ("rules", key, name)
        cached = self._mem.get(mem_key)
        if cached and cached[0] == fetched_at and cached[1] is not None:
            return copy.deepcopy(cached[1])
        rules = rules_from_schema(self.schema(cid), self._klass_map(), name)
        self._mem[mem_key] = (fetched_at, rules)
        return copy.deepcopy(rules)

    def rules_file(self, cid, path=None) -> str:
        key = str(cid)
        rules = self.rules(cid, path)
        path = (self.cache_dir / "field-rules" / f"{key}.json").resolve()
        current = _read_json(path, None)
        if current != rules:
            _write_json(path, rules)
        return str(path)

    # ---- 规格规则 ----
    def _rule_data(self) -> dict:
        if self._rule_doc is None:
            data = _read_json(self._rule_path, {})
            if not isinstance(data, dict) or not isinstance(data.get("items"), dict):
                data = {"items": {}}
            self._rule_doc = data
        return self._rule_doc

    def _save_rule(self) -> None:
        with self._cache_lock():
            disk = _read_json(self._rule_path, {})
            merged = _merge_cache_doc(disk, self._rule_data())
            _write_json(self._rule_path, merged)
            self._rule_doc = merged

    def update_rule(self, cid) -> dict:
        key = str(cid)
        now = self.clock()
        doc = self._rule_data()
        entry = doc["items"].get(key)
        if isinstance(entry, dict) and isinstance(entry.get("rule"), dict):
            if now - float(entry.get("fetched_at") or 0) < self.rule_ttl:
                return entry["rule"]
        rule = self._call("POST", "/product/getProductUpdateRule", {"category_id": int(cid)})
        if not isinstance(rule, dict):
            raise LiveError("getProductUpdateRule 返回结构异常")
        doc["items"][key] = {"fetched_at": now, "rule": rule}
        self._save_rule()
        return rule

    def color_capability(self, cid) -> dict:
        capability = color_capability_from_rule(self.update_rule(cid))
        if capability is None:
            raise LiveError(f"类目 {cid} 没有颜色规格维度")
        return capability


_default_catalog = None


def get_catalog() -> LiveCatalog:
    global _default_catalog
    if _default_catalog is None:
        _default_catalog = LiveCatalog()
    return _default_catalog


def reset_catalog() -> None:
    global _default_catalog
    _default_catalog = None
