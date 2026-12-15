import copy
import json
from pathlib import Path

SEED_PATH = Path(__file__).resolve().parents[3] / "resources" / "config" / "rules-seed.json"


def _merge(base, over):
    if isinstance(base, dict) and isinstance(over, dict):
        out = dict(base)
        for k, v in over.items():
            out[k] = _merge(base[k], v) if k in base else copy.deepcopy(v)
        return out
    return copy.deepcopy(over)


def load_rules(rows: list[dict] | None = None) -> dict:
    rules = json.loads(SEED_PATH.read_text(encoding="utf-8"))
    for row in rows or []:
        cfg = row["配置JSON"]
        if isinstance(cfg, str):
            cfg = json.loads(cfg)
        key = row["规则键"]
        rules[key] = _merge(rules[key], cfg) if key in rules else cfg
    return rules
