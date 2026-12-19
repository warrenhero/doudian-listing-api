"""Read operator-confirmed products from the customer Base and shape them for draft_guard.plan. Read-only."""
import json
import re
import sys
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import base_gateway

CONTRACT_PATH = Path(__file__).resolve().parents[2] / 'resources' / 'config' / 'base-contract.json'
CONTRACT = json.loads(CONTRACT_PATH.read_text(encoding='utf-8'))
ORIGIN = {'ERP': 'customer', '水洗标OCR': 'customer', '人工': 'customer', '默认值': 'customer', '看图': 'customer_confirmed'}
BLOCKED_DRAFT = ('草稿已保存', '填充中', '未知')


class NotConfirmed(ValueError):
    pass


def _one(v):
    """Single-select cells arrive as ["x"]; accept plain strings too."""
    if isinstance(v, list):
        return v[0] if v else None
    return v


def _link(rid):
    return [{'id': rid}]


def _linked(row, key, rid):
    """Fail closed: a missing/empty association never matches an arbitrary product."""
    v = row.get(key)
    if isinstance(v, dict):
        v = [v]
    if not isinstance(v, list) or not v:
        return False
    return any(isinstance(x, dict) and x.get('id') == rid for x in v)


_PCT = re.compile(r'(\d+(?:\.\d+)?)\s*%')
UNITS = {'身高': 'cm'}


def _parts(text, name_first):
    """Parse on the % sign only, so names containing spaces survive. Raises ValueError unless parts sum to exactly 100."""
    hits = list(_PCT.finditer(text))
    if not hits:
        raise ValueError('无百分比')
    parts, prev = [], 0
    for i, m in enumerate(hits):
        if name_first:  # 棉65% 涤纶35%
            name = text[prev:m.start()]
            prev = m.end()
        else:  # 44.6%棉 55.4%低弹丝
            name = text[m.end():hits[i + 1].start() if i + 1 < len(hits) else len(text)]
        name = name.strip()
        if not name:
            raise ValueError('成分名为空')
        parts.append({'name': name, 'percent': float(m.group(1)) if '.' in m.group(1) else int(m.group(1))})
    if not name_first and text[:hits[0].start()].strip() or name_first and text[prev:].strip():
        raise ValueError('成分文本含无法解析的残余')
    if len({p['name'] for p in parts}) != len(parts):
        raise ValueError('重复成分')
    if sum(Decimal(m.group(1)) for m in hits) != 100:
        raise ValueError('成分合计不为100%')
    return parts


def normalize_value(key, text):
    """Turn A's text cell into the shape draft_guard expects; raise ValueError (fact becomes a gap) when it cannot be done exactly."""
    if not isinstance(text, str):
        return text
    if key == '面料材质':
        return {'面料': _parts(text, name_first=False)}
    if key == '里料材质成分含量':
        _parts(text, name_first=True)  # validated only; the platform field is free text
        return text
    if text.lstrip()[:1] in ('[', '{'):
        value = json.loads(text)
        if isinstance(value, dict) and set(value) == {'最小', '最大'}:
            return [value['最小'], value['最大']]
        return value
    return text


def facts_from_rows(rows, issues=None):
    facts = {}
    for r in rows:
        src = _one(r.get('来源'))
        status = _one(r.get('状态'))
        if not src and status == '已填':
            src = '人工'  # operator hand-filled row without 来源
        origin = ORIGIN.get(src)
        if status != '已填' or origin is None or r.get('值') in (None, ''):
            continue
        try:
            value = normalize_value(r['字段键'], r['值'])
        except ValueError as exc:  # includes json.JSONDecodeError
            if issues is not None:
                issues.append(f"{r.get('record_id')}: 字段「{r.get('字段键')}」值无法解析（{exc}），已跳过")
            continue
        fact = {'value': value, 'source_ref': f"base:{CONTRACT['tables']['fields']}/{r['record_id']}",
                'origin': origin, 'nature': 'real'}
        if r['字段键'] in UNITS and isinstance(value, list):
            fact['unit'] = UNITS[r['字段键']]
        facts[r['字段键']] = fact
    return facts


def load_confirmed(base_token, tables, batch_no, read_rows=base_gateway.read_rows, allow_rerun=False):
    batches = read_rows(base_token, tables['batches'], {'logic': 'and', 'conditions': [['批次号', '==', batch_no]]})
    if len(batches) != 1:
        raise NotConfirmed(f'批次 {batch_no} 未找到或不唯一')
    batch = batches[0]
    products = read_rows(base_token, tables['products'], {'logic': 'and', 'conditions': [['批次', 'intersects', _link(batch['record_id'])]]})
    seen_keys = {}
    duplicates = []
    for p in products:
        key = p.get('款式键')
        if key in seen_keys:
            if key not in duplicates:
                duplicates.append(key)
        else:
            seen_keys[key] = p.get('record_id')
    if duplicates:
        raise NotConfirmed(f'批次 {batch_no} 存在重复款式键：{"、".join(str(k) for k in duplicates)}')
    blocked = ('填充中', '未知') if allow_rerun else BLOCKED_DRAFT
    out, skipped = [], []
    for p in products:
        key = p.get('款式键')
        if _one(p.get('资料状态')) != '已确认':
            skipped.append(f'{key}: 资料状态不是已确认')
            continue
        if _one(p.get('草稿状态')) in blocked:
            skipped.append(f'{key}: 草稿状态为{_one(p.get("草稿状态"))}')
            continue
        rid = p['record_id']
        frows = read_rows(base_token, tables['fields'], {'logic': 'and', 'conditions': [['款', 'intersects', _link(rid)]]})
        srows = read_rows(base_token, tables['sku_images'], {'logic': 'and', 'conditions': [['关联商品', 'intersects', _link(rid)]]})
        mine = [s for s in srows if _linked(s, '关联商品', rid)]
        skus = [{'merchant_code': str(s['商品编码']), 'spec': {'颜色': s.get('颜色', ''), '尺码': s.get('尺码', '')},
                 'spec_source_ref': f"base:{CONTRACT['tables']['sku_images']}/{s['record_id']}"}
                for s in mine if s.get('商品编码') not in (None, '')]
        no_code = [f"{s['record_id']}: SKU 行缺商品编码，已跳过" for s in mine if s.get('商品编码') in (None, '')]
        fact_issues = []
        facts = facts_from_rows([r for r in frows if _linked(r, '款', rid)], issues=fact_issues)
        out.append({'style_key': key, 'product_rid': rid, 'category': p.get('类目'), 'shop': batch.get('目标店铺'),
                    'title': p.get('标题') or '', 'draft_state': _one(p.get('草稿状态')),
                    'draft_id': _one(p.get('草稿ID')) or None,
                    'facts': facts, 'skus': skus,
                    'skipped_skus': no_code, 'skipped_facts': fact_issues})
    if not out:
        raise NotConfirmed('批次 %s 没有可处理的已确认款：%s' % (batch_no, '；'.join(skipped) or '无商品'))
    return out
