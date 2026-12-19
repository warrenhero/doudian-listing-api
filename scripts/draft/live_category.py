#!/usr/bin/env python3
"""Build B-stage category rules from live Doudian APIs instead of static category dictionaries."""
from __future__ import annotations

import re

import fill_plan

INPUT_TYPES = {
    'select': 'single',
    'multi_select': 'multi',
    'text': 'text',
    'measure': 'measure',
    'multi_value_measure': 'composition',
}


def _norm_path(text):
    return re.sub(r'\s*>\s*', ' > ', str(text or '').strip())


def _flag(value):
    """Parse JSON bool, 0/1 numbers or common enum strings consistently."""
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return value == 1
    if isinstance(value, str):
        text = value.strip().lower()
        if text in ('1', 'true', 'yes', 'y', 'on'):
            return True
        if text in ('0', 'false', 'no', 'n', 'off', ''):
            return False
    return False


def _nodes(data):
    if isinstance(data, list):
        return data
    if isinstance(data, dict):
        for key in ('category_list', 'list', 'data'):
            if isinstance(data.get(key), list):
                return data[key]
    raise ValueError('getShopCategory 返回结构异常：缺少类目列表')


def find_cids_by_path(cli, path):
    """Return matching leaf category ids from the live /shop/getShopCategory tree."""
    parts = [p.strip() for p in _norm_path(path).split(' > ') if p.strip()]
    if not parts:
        return set()
    matches = set()
    seen = set()

    def walk(cid, depth):
        if cid in seen:
            return
        seen.add(cid)
        nodes = _nodes(cli.api('POST', '/shop/getShopCategory', {'cid': int(cid)}))
        for node in nodes:
            if str(node.get('name') or '').strip() != parts[depth]:
                continue
            nid = node.get('id')
            if nid in (None, ''):
                continue
            if depth == len(parts) - 1:
                if node.get('is_leaf'):
                    matches.add(int(nid))
            else:
                walk(int(nid), depth + 1)

    walk(0, 0)
    return matches


def _input_kind(prop):
    name = prop.get('property_name')
    if name in fill_plan.SEARCH_FIELDS:
        return 'search'
    kind = prop.get('type')
    return INPUT_TYPES.get(kind, str(kind or ''))


def _path_parts(path, cid):
    if isinstance(path, (list, tuple)):
        return [str(p) for p in path if str(p).strip()]
    if isinstance(path, str) and path.strip():
        return [p.strip() for p in _norm_path(path).split(' > ') if p.strip()]
    return [str(cid)]


def category_from_live(cid, schema, rule, path=None):
    """Convert /product/getCatePropertyV2 + /product/getProductUpdateRule data to the category shape fill_plan uses."""
    data = schema.get('data') if isinstance(schema, dict) else schema
    if not isinstance(data, list):
        raise ValueError('getCatePropertyV2 返回结构异常：缺少属性列表')
    properties = []
    for prop in data:
        name = prop.get('property_name') if isinstance(prop, dict) else None
        if not name:
            raise ValueError('getCatePropertyV2 返回结构异常：属性缺少 property_name')
        options = [{'name': o['name']} for o in (prop.get('options') or [])
                   if isinstance(o, dict) and o.get('name') not in (None, '')]
        properties.append({
            'name': name,
            'input': _input_kind(prop),
            'required': bool(prop.get('required')),
            'allow_custom': _flag(prop.get('diy_type')),
            'options': options,
        })

    spec_rule = (rule or {}).get('product_spec_rule') if isinstance(rule, dict) else None
    details = (spec_rule or {}).get('required_spec_details') if isinstance(spec_rule, dict) else None
    if not isinstance(details, list) or not details:
        raise ValueError('getProductUpdateRule 返回结构异常：缺少规格维度')
    dimensions = []
    for dim in details:
        if not isinstance(dim, dict) or not dim.get('sell_property_name'):
            raise ValueError('getProductUpdateRule 返回结构异常：规格维度缺少名称')
        values = [{'name': v['sell_property_value_name']}
                  for v in (dim.get('property_values') or [])
                  if isinstance(v, dict) and v.get('sell_property_value_name') not in (None, '')]
        dimensions.append({
            'name': dim['sell_property_name'],
            'allow_custom': _flag(dim.get('support_diy')),
            'values': values,
        })

    template_rule = (rule or {}).get('component_template_rule') if isinstance(rule, dict) else None
    size_dims = (template_rule or {}).get('size_dimensions') if isinstance(template_rule, dict) else None
    size_dims = size_dims if isinstance(size_dims, dict) else {}
    useful = list(size_dims.get('useful_dimensions') or [])
    other = list(size_dims.get('other_dimensions') or [])
    return {
        'category_id': int(cid),
        'path': _path_parts(path, cid),
        'properties': properties,
        'spec': {'dimensions': dimensions, 'limits': {}},
        'size_table': {
            'basic_dimensions': useful,
            'useful_dimensions': useful,
            'other_dimensions': other,
        },
    }
