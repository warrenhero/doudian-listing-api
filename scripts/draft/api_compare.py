#!/usr/bin/env python3
"""Compare addV2 payload with /product/detail readback (show_draft="true")."""
from __future__ import annotations

import json
import re

_IMG_SRC = re.compile(r'<img\b[^>]*\bsrc=["\']([^"\']+)["\']', re.I)
_MAT = re.compile(r'(ecom-shop-material/[^?\s"\'<>]+)')


def normalize_url(url):
    text = str(url or '').strip()
    m = _MAT.search(text)
    return m.group(1) if m else text


def _parse_json(value):
    if isinstance(value, str):
        try:
            return json.loads(value)
        except ValueError:
            return value
    return value


def _int(value):
    try:
        return int(value)
    except (TypeError, ValueError):
        return value


def _spec_value_id(mapping):
    """Unified spec value id extraction: value_id first, then id/spec_detail_id."""
    if not isinstance(mapping, dict):
        return 0
    for key in ('value_id', 'id', 'spec_detail_id'):
        if key not in mapping or mapping.get(key) in (None, ''):
            continue
        raw = mapping.get(key)
        if isinstance(raw, bool):
            continue
        try:
            return int(raw)
        except (TypeError, ValueError):
            continue
    return 0


def _parse_specs(text):
    dims = []
    for part in str(text or '').split('^'):
        name, _, values = part.partition('|')
        dims.append((name, [v for v in values.split(',') if v] if values else []))
    return dims


def _field(payload, field, expected, actual):
    return {'field': field, 'expected': expected, 'actual': actual}


def _norm_format_entry(entry):
    mi = entry.get('measure_info')
    out = {
        'value': _int(entry.get('Value', entry.get('value', 0)) or 0),
        'name': str(entry.get('Name', entry.get('name', ''))),
        'diy_type': _int(entry.get('diy_type', 0) or 0),
    }
    if mi:
        out['measure_info'] = {
            'template_id': _int(mi.get('template_id')),
            'values': [[_int(v.get('module_id')), str(v.get('value', '')), _int(v.get('unit_id', 0) or 0)]
                       for v in mi.get('values') or []],
        }
    return out


def _canon_entries(entries):
    norm = [_norm_format_entry(e) for e in entries or []]
    return sorted(norm, key=lambda e: json.dumps(e, ensure_ascii=False, sort_keys=True))


def _compare_format(payload, detail, diffs, cleared):
    try:
        expected = json.loads(payload.get('product_format_new') or '{}')
    except ValueError:
        diffs.append(_field(payload, 'product_format_new', payload.get('product_format_new'), 'invalid json'))
        return
    actual = _parse_json(detail.get('product_format_new')) or {}
    if not isinstance(actual, dict):
        actual = {}
    for pid, entries in expected.items():
        got = actual.get(pid)
        if got is None:
            diffs.append(_field(payload, f'product_format_new:{pid}', _canon_entries(entries), None))
        elif _canon_entries(entries) != _canon_entries(got):
            diffs.append(_field(payload, f'product_format_new:{pid}', _canon_entries(entries),
                                _canon_entries(got)))
    for pid in cleared or ():
        got = actual.get(str(pid))
        if got:
            diffs.append(_field(payload, f'product_format_new:{pid}(clear)', [], got))


def _compare_specs(payload, detail, prices, diffs):
    want = _parse_specs(payload.get('specs'))
    got = detail.get('specs')
    actual = []
    if isinstance(got, list):
        for dim in got:
            values = dim.get('values') or []
            vals = [_spec_value_id(v) for v in values]
            names = [v.get('name') for v in values]
            actual.append((dim.get('name'), names, vals))
    value_ids = {}
    for sku in prices:
        for prop in sku.get('sell_properties') or []:
            value_ids.setdefault(prop.get('property_name'), {}).setdefault(prop.get('value_name'),
                                                                         _int(prop.get('value_id', 0)))
    planned = []
    for name, names in want:
        planned.append((name, names, [value_ids.get(name, {}).get(n, 0) for n in names]))
    ok = len(planned) == len(actual)
    if ok:
        for (wn, wnames, wids), (gn, gnames, gids) in zip(planned, actual):
            if wn != gn or wnames != gnames:
                ok = False
                break
            for wid, gid in zip(wids, gids):
                if wid != 0 and wid != gid:
                    ok = False
                    break
            if not ok:
                break
    if not ok:
        diffs.append(_field(payload, 'specs', planned,
                            [(n, names, ids) for n, names, ids in actual]))


def _sku_key(sku):
    code = str(sku.get('code') or '')
    if code:
        return code
    if sku.get('spec_detail_name1') is not None or sku.get('spec_detail_name2') is not None:
        return f"{sku.get('spec_detail_name1') or ''}/{sku.get('spec_detail_name2') or ''}"
    names = [str(p.get('value_name') or '') for p in sku.get('sell_properties') or []][:2]
    while len(names) < 2:
        names.append('')
    return '/'.join(names)


def _norm_sell_props(props):
    out = []
    for p in props or []:
        out.append({
            'property_id': _int(p.get('property_id', p.get('perperty_id', 0))),
            'property_name': p.get('property_name'),
            'value_id': _int(p.get('value_id', 0)),
            'value_name': p.get('value_name'),
            'remark': p.get('remark') or '',
        })
    return out


def _same_sell_props(expected, actual):
    if len(expected) != len(actual):
        return False
    for e, a in zip(expected, actual):
        for key in ('property_name', 'value_name', 'remark'):
            if e[key] != a[key]:
                return False
        if e['value_id'] != 0 and e['value_id'] != a['value_id']:
            return False
        if e['property_id'] and e['property_id'] != a['property_id']:
            return False
    return True


def _compare_prices(payload, detail, diffs):
    prices = _parse_json(payload.get('spec_prices')) or []
    actual = _parse_json(detail.get('spec_prices'))
    if not isinstance(actual, list):
        actual = []
    if len(actual) != len(prices):
        diffs.append(_field(payload, 'spec_prices:count', len(prices), len(actual)))
    actual_by_key = {}
    for sku in actual:
        key = _sku_key(sku)
        if key in actual_by_key:
            diffs.append(_field(payload, f'spec_prices:{key}:duplicate', '唯一 SKU 标识', '重复'))
        else:
            actual_by_key[key] = sku
    seen = set()
    for sku in prices:
        key = _sku_key(sku)
        if key in seen:
            diffs.append(_field(payload, f'spec_prices:{key}:duplicate', '唯一 SKU 标识', '重复'))
        seen.add(key)
        got = actual_by_key.get(key)
        if got is None:
            diffs.append(_field(payload, f'spec_prices:{key}', sku, None))
            continue
        for field in ('price', 'stock_num', 'code'):
            if _int(got.get(field)) != _int(sku.get(field)):
                diffs.append(_field(payload, f'spec_prices:{key}:{field}', sku.get(field), got.get(field)))
        want_props = _norm_sell_props(sku.get('sell_properties'))
        got_props = _norm_sell_props(got.get('sell_properties'))
        if not _same_sell_props(want_props, got_props):
            diffs.append(_field(payload, f'spec_prices:{key}:sell_properties', want_props, got_props))
    return prices


def _compare_spec_pics(payload, detail, prices, diffs):
    dims = _parse_specs(payload.get('specs'))
    colors = dims[0][1] if dims else []
    parts = [u for u in str(payload.get('spec_pic') or '').split(',') if u]
    if len(parts) != len(colors):
        diffs.append(_field(payload, 'spec_pic', colors, parts))
        return
    want = {c: normalize_url(u) for c, u in zip(colors, parts)}
    color_dim_name = dims[0][0] if dims else None
    id_to_color = {}
    for dim in detail.get('specs') or []:
        if dim.get('name') == color_dim_name:
            for v in dim.get('values') or []:
                vid = _spec_value_id(v)
                name = v.get('name')
                if vid or name is not None:
                    id_to_color[vid] = name
    got = {}
    for item in detail.get('spec_pics') or []:
        if not isinstance(item, dict):
            continue
        vid = _spec_value_id(item)
        name = id_to_color.get(vid)
        explicit_name = item.get('name') or item.get('spec_detail_name')
        if name is None:
            name = explicit_name if explicit_name is not None else str(item.get('spec_detail_id'))
        elif explicit_name is not None and explicit_name != name:
            name = f'{name}/{explicit_name}'
        got[name] = normalize_url(item.get('pic'))
    if want != got:
        diffs.append(_field(payload, 'spec_pic', want, got))


def _mask_mobile(number):
    text = str(number)
    if len(text) < 7:
        return text
    return f'{text[:3]}******{text[-2:]}'


def _three_to_four_urls(detail):
    listed = detail.get('main_pic_3_4')
    if isinstance(listed, list) and listed:
        return listed
    raw = detail.get('main_image_three_to_four')
    if isinstance(raw, list):
        return raw
    if not raw:
        return listed if isinstance(listed, list) else []
    parsed = _parse_json(raw)
    if isinstance(parsed, list):
        return parsed
    text = str(raw).strip()
    if text.startswith('[') and text.endswith(']'):
        text = text[1:-1].strip()
    if not text:
        return []
    return text.split('|') if '|' in text else text.split()


def compare(payload, detail, cleared=()):
    """Return list of {field, expected, actual}; empty means readback matches the payload."""
    diffs = []
    detail = detail or {}
    if payload.get('name') != detail.get('name'):
        diffs.append(_field(payload, 'name', payload.get('name'), detail.get('name')))
    third_cid = (detail.get('category_detail') or {}).get('third_cid')
    if _int(third_cid) != _int(payload.get('category_leaf_id')):
        diffs.append(_field(payload, 'category_leaf_id', payload.get('category_leaf_id'), third_cid))
    simple_int = ('standard_brand_id', 'freight_id', 'reduce_type', 'start_sale_type', 'delivery_delay_day',
                  'presell_type')
    for field in simple_int:
        if field in payload and _int(detail.get(field)) != _int(payload.get(field)):
            diffs.append(_field(payload, field, payload.get(field), detail.get(field)))
    if payload.get('after_sale_service') is not None:
        got = _parse_json(detail.get('after_sale_service'))
        if got != payload.get('after_sale_service'):
            diffs.append(_field(payload, 'after_sale_service', payload.get('after_sale_service'), got))
    mobile = payload.get('mobile') or ''
    got_mobile = detail.get('mobile') or ''
    if mobile:
        if got_mobile not in (_mask_mobile(mobile), mobile):
            diffs.append(_field(payload, 'mobile', _mask_mobile(mobile), got_mobile))
    elif got_mobile:
        diffs.append(_field(payload, 'mobile', '', got_mobile))
    if payload.get('outer_product_id'):
        if str(detail.get('outer_product_id', '')) != str(payload['outer_product_id']):
            diffs.append(_field(payload, 'outer_product_id', payload['outer_product_id'],
                                detail.get('outer_product_id')))
    if payload.get('size_info_template_id'):
        if str(detail.get('size_info_template_id', '')) != str(payload['size_info_template_id']):
            diffs.append(_field(payload, 'size_info_template_id', payload['size_info_template_id'],
                                detail.get('size_info_template_id')))
    if _int(detail.get('draft_status')) != 1:
        diffs.append(_field(payload, 'draft_status', 1, detail.get('draft_status')))

    want_pic = [normalize_url(u) for u in str(payload.get('pic') or '').split('|') if u]
    got_pic = [normalize_url(u) for u in detail.get('pic') or []]
    if want_pic != got_pic:
        diffs.append(_field(payload, 'pic', want_pic, got_pic))

    if 'main_image_three_to_four' in payload:
        want_34 = [normalize_url(u) for u in str(payload.get('main_image_three_to_four') or '').split('|') if u]
        got_34 = [normalize_url(u) for u in _three_to_four_urls(detail)]
        if want_34 != got_34:
            diffs.append(_field(payload, 'main_image_three_to_four', want_34, got_34))

    if 'white_back_ground_pic_url' in payload:
        want_w = normalize_url(payload.get('white_back_ground_pic_url'))
        got_w = normalize_url(detail.get('white_back_ground_pic_url'))
        if want_w != got_w:
            diffs.append(_field(payload, 'white_back_ground_pic_url', want_w, got_w))

    want_desc = [normalize_url(u) for u in str(payload.get('description') or '').split('|') if u]
    got_desc = [normalize_url(u) for u in _IMG_SRC.findall(str(detail.get('description') or ''))]
    if want_desc != got_desc:
        diffs.append(_field(payload, 'description', want_desc, got_desc))

    _compare_format(payload, detail, diffs, cleared)
    prices = _compare_prices(payload, detail, diffs)
    _compare_specs(payload, detail, prices, diffs)
    _compare_spec_pics(payload, detail, prices, diffs)
    return diffs
