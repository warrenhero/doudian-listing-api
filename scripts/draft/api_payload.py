#!/usr/bin/env python3
"""Map confirmed job v2 + live schema/rule + material URLs to doudian /product/addV2 payload."""
from __future__ import annotations

import json
import re
from decimal import Decimal, InvalidOperation

import fill_plan

NO_BRAND_ID = 596120136
EMOJI = re.compile('[\U0001F000-\U0001FAFF\u2600-\u27BF]')


class PayloadError(ValueError):
    pass


def normalize_schema(schema):
    """Return {property_id(int): property dict} from /product/getCatePropertyV2 data."""
    data = schema.get('data') if isinstance(schema, dict) else schema
    if not isinstance(data, list):
        raise PayloadError('getCatePropertyV2 返回结构异常：缺少属性列表')
    out = {}
    for prop in data:
        try:
            out[int(prop['property_id'])] = prop
        except (KeyError, TypeError, ValueError) as exc:
            raise PayloadError(f'类目属性缺少 property_id：{str(prop)[:120]}') from exc
    return out


def _props_by_name(props):
    return {p.get('property_name'): p for p in props.values()}


def pick_brand_id(brand, brand_data):
    """Resolve brand name to standard_brand_id using /brand/list result."""
    name = str(brand or '').strip()
    if not name:
        raise PayloadError('缺品牌，无法确定 standard_brand_id')
    if name == '无品牌':
        return NO_BRAND_ID
    pool = []
    if isinstance(brand_data, dict):
        pool = list(brand_data.get('auth_brand_list') or []) + list(brand_data.get('brand_list') or [])
    keys = ('name_cn', 'name_en', 'brand_name_c_n', 'brand_name_e_n')
    hits = [b for b in pool if any(str(b.get(k) or '').strip() == name for k in keys)]
    if not hits:
        hits = [b for b in pool if any(str(b.get(k) or '').strip().casefold() == name.casefold() for k in keys)]
    ids = {str(b.get('brand_id')) for b in hits if b.get('brand_id') not in (None, '')}
    if len(ids) == 1:
        return int(next(iter(ids)))
    if not ids:
        raise PayloadError(f'品牌未找到：{name}')
    raise PayloadError(f'品牌匹配到多个 id：{name} -> {sorted(ids)}')


def _delivery_delay_day(shipping, rule):
    if shipping is None:
        raise PayloadError('缺现货发货时间（首次上新现货发货时间），不能默认当日发')
    text = str(shipping).strip()
    if not text:
        raise PayloadError('缺现货发货时间（首次上新现货发货时间），不能默认当日发')
    if text in ('0', '0小时'):
        hours = 0
    else:
        m = re.fullmatch(r'(\d+)小时', text)
        if not m:
            raise PayloadError(f'无法识别的现货发货时间：{shipping}')
        hours = int(m.group(1))
    day = {0: 9999, 24: 1, 48: 2}.get(hours)
    if day is None:
        raise PayloadError(f'不支持的现货发货时间：{shipping}')
    allowed = (((rule or {}).get('fulfillment_rule') or {}).get('normal_rule') or {}).get('delay_options')
    if allowed and day not in allowed:
        raise PayloadError(f'平台不允许的发货时效：{shipping} -> {day} 天（允许 {allowed}）')
    return day


SEVEN_DAY_RETURN = {'1': '1', '5': '2'}


def _after_sale(rule):
    opts = (((rule or {}).get('after_sale_rule') or {}).get('supply_day_return_rule') or {}).get('options') or []
    if not opts:
        return None
    opt = opts[0]
    value = str(opt.get('value') or '')
    days, sep, code = value.partition('-')
    if not sep:
        raise PayloadError(f'售后规则 selector 格式异常：{value}')
    return_type = SEVEN_DAY_RETURN.get(code)
    if return_type is None:
        raise PayloadError(f'不支持的 7 天无理由政策代号：{value}')
    return {'supply_7day_return': return_type, 'supply_day_return_code': code,
            'supply_day_return_copywriting': opt.get('name') or '',
            'supply_day_return_days': days, 'supply_day_return_selector': value}


def _price_cents(raw):
    try:
        value = Decimal(str(raw).strip())
    except (InvalidOperation, ValueError):
        raise PayloadError(f'草稿价格式错误：{raw!r}')
    if not value.is_finite():
        raise PayloadError(f'草稿价格式错误：{raw!r}')
    cents = value * 100
    if value <= 0 or cents != cents.to_integral_value():
        raise PayloadError(f'草稿价必须大于 0 且最多两位小数：{raw!r}')
    return int(cents)


def _stock(raw):
    text = '' if raw is None else str(raw).strip()
    if text == '':
        raise PayloadError('缺初始库存')
    try:
        value = int(text)
    except ValueError:
        raise PayloadError(f'初始库存必须是非负整数：{raw!r}')
    if value < 0:
        raise PayloadError(f'初始库存不能为负：{raw!r}')
    return value


def _material_entries(prop, material):
    templates = prop.get('measure_templates') or []
    if not templates:
        raise PayloadError('面料材质缺少 measure_templates（getCatePropertyV2）')
    tmpl = templates[0]
    modules = tmpl.get('value_modules') or []
    m_name = next((m for m in modules if not m.get('units')), None)
    m_pct = next((m for m in modules if m.get('units')), None)
    if len(modules) != 2 or m_name is None or m_pct is None:
        raise PayloadError('面料材质度量模板结构不支持（需要名称+百分比两段）')
    unit = m_pct['units'][0]
    entries = []
    for name, pct in material:
        vals = [
            {'module_id': m_name['module_id'], 'value': str(name), 'unit_id': 0, 'unit_name': '',
             'prefix': m_name.get('prefix', ''), 'suffix': m_name.get('suffix', ''),
             'prefix_id': 0, 'suffix_id': 0, 'value_id': 0},
            {'module_id': m_pct['module_id'], 'value': str(pct), 'unit_id': unit.get('unit_id', 0),
             'unit_name': unit.get('unit_name', '%'), 'prefix': m_pct.get('prefix', ''),
             'suffix': m_pct.get('suffix', ''), 'prefix_id': 0, 'suffix_id': 0, 'value_id': 0},
        ]
        entries.append({'value': 0, 'name': f'{name}{pct}%', 'diy_type': 1,
                        'measure_info': {'template_id': tmpl['template_id'], 'values': vals}})
    return entries


def _field_entries(field, prop):
    label, kind, values = field['label'], field['kind'], field['values']
    if kind == 'text':
        return [{'value': 0, 'name': str(v), 'diy_type': 0} for v in values]
    options = {o.get('name'): o for o in prop.get('options') or []}
    entries = []
    for value in values:
        opt = options.get(value)
        if opt is not None:
            raw_id = opt.get('value_id', opt.get('value'))
            try:
                vid = int(raw_id)
            except (TypeError, ValueError):
                raise PayloadError(f'属性「{label}」选项缺少 value_id：{value}')
            entries.append({'value': vid, 'name': opt.get('name', value), 'diy_type': 0})
        elif prop.get('diy_type') == 1 or field.get('create'):
            entries.append({'value': 0, 'name': str(value), 'diy_type': 1})
        else:
            raise PayloadError(f'属性「{label}」无标准选项且不允许自定义：{value}')
    return entries


def _spec_dim(rule, name):
    details = ((rule or {}).get('product_spec_rule') or {}).get('required_spec_details') or []
    for d in details:
        if d.get('sell_property_name') == name:
            return d
    raise PayloadError(f'类目规格规则缺少维度：{name}')


def _dim_value_ids(dim, kind):
    values = {}
    for v in dim.get('property_values') or []:
        if v.get('sell_property_value_name') not in (None, ''):
            values[str(v['sell_property_value_name'])] = int(v['sell_property_value_id'])
    return values


def _build_specs(job, rule, images):
    dims = job.get('spec_dims') or {}
    if not dims.get('color') or not dims.get('size'):
        raise PayloadError('job 缺 spec_dims')
    color_dim = _spec_dim(rule, dims['color'])
    size_dim = _spec_dim(rule, dims['size'])
    color_ids = _dim_value_ids(color_dim, 'color')
    size_ids = _dim_value_ids(size_dim, 'size')

    color_id_map = {}
    for color in job['colors']:
        if color in color_ids:
            color_id_map[color] = color_ids[color]
        elif color in (job.get('custom_colors') or []) and color_dim.get('support_diy'):
            color_id_map[color] = 0
        else:
            raise PayloadError(f'颜色不在平台规格选项且不允许自定义：{color}')
    sizes = sorted(set(s['size'] for s in job['skus']), key=fill_plan.size_sort_key)
    size_id_map = {}
    for size in sizes:
        if size not in size_ids:
            raise PayloadError(f'尺码不在平台规格选项：{size}')
        size_id_map[size] = size_ids[size]

    spec_pic_map = (images or {}).get('spec_by_color') or {}
    pics = []
    for color in job['colors']:
        url = spec_pic_map.get(color)
        if not url:
            raise PayloadError(f'规格图缺 {color}')
        pics.append(url)

    specs = f"{dims['color']}|{','.join(job['colors'])}^{dims['size']}|{','.join(sizes)}"
    prices = []
    for sku in job['skus']:
        color, size = sku['color'], sku['size']
        prices.append({
            'spec_detail_name1': color,
            'spec_detail_name2': size,
            'spec_detail_name3': '',
            'sell_properties': [
                {'property_id': int(color_dim['sell_property_id']), 'property_name': dims['color'],
                 'value_id': color_id_map[color], 'value_name': color, 'remark': ''},
                {'property_id': int(size_dim['sell_property_id']), 'property_name': dims['size'],
                 'value_id': size_id_map[size], 'value_name': size,
                 'remark': (job.get('size_remarks') or {}).get(size, '')},
            ],
            'stock_num': _stock(sku.get('stock')),
            'price': _price_cents(sku.get('price')),
            'code': str(sku.get('code') or ''),
            'step_stock_num': 0,
            'supplier_id': '',
            'outer_sku_id': '',
        })
    return specs, prices, ','.join(pics), sizes


def build_payload(job, schema, rule, images, options):
    if job.get('job_version') != 2:
        raise PayloadError('旧版 job，请重新用 fill_plan.py build')
    opts = options or {}
    title = str(opts.get('title') or '').strip()
    if not (8 <= len(title) <= 60) or EMOJI.search(title):
        raise PayloadError(f'商品标题不符合平台要求（8–60 字符、无 emoji）：{title!r}')
    if opts.get('brand_id') in (None, ''):
        raise PayloadError('缺 brand_id')
    if opts.get('freight_id') in (None, ''):
        raise PayloadError('缺 freight_id')
    mobile = str(opts.get('mobile') or '').strip()
    if not mobile:
        raise PayloadError('缺 mobile（客服电话）：请在 resources/config/doudian-api.json 配置 mobile')
    images = images or {}
    main = list(images.get('main') or [])
    main_3_4 = list(images.get('main_3_4') or [])
    white_bg = list(images.get('white_bg') or [])
    detail = list(images.get('detail') or [])
    if not main:
        raise PayloadError('主图不能为空')
    if len(main) > 5:
        raise PayloadError(f'主图最多 5 张，当前 {len(main)} 张')
    if len(main_3_4) > 5:
        raise PayloadError(f'主图3:4 最多 5 张，当前 {len(main_3_4)} 张')
    if not detail:
        raise PayloadError('商详图不能为空（description 为平台必填项）')
    if len(detail) > 50:
        raise PayloadError(f'商详图最多 50 张，当前 {len(detail)} 张')

    props = normalize_schema(schema)
    by_name = _props_by_name(props)
    fmt = {}
    if job.get('material'):
        prop = by_name.get('面料材质')
        if prop is None:
            raise PayloadError('类目属性 schema 缺少「面料材质」')
        fmt[str(prop['property_id'])] = _material_entries(prop, job['material'])
    for field in job.get('fields') or []:
        if field['label'] == '品牌':
            continue  # brand is passed as standard_brand_id
        prop = by_name.get(field['label'])
        if prop is None:
            raise PayloadError(f'类目属性 schema 缺少「{field["label"]}」')
        fmt[str(prop['property_id'])] = _field_entries(field, prop)

    specs, prices, spec_pic, _sizes = _build_specs(job, rule, images)
    total = len(main) + len(detail) + len(job['colors'])
    if total > 50:
        raise PayloadError(f'主图+商详+规格图合计 {total} 张，超过平台 50 张上限')

    stock_count = (job.get('fulfillment') or {}).get('stock_count')
    reduce_type = {'付款减库存': 2, '拍下减库存': 1}.get(stock_count)
    if reduce_type is None:
        raise PayloadError(f'未知的订单库存计数：{stock_count!r}')

    payload = {
        'product_type': 0,
        'category_leaf_id': int(opts.get('category_leaf_id') or 0),
        'name': title,
        'pic': '|'.join(main),
        'description': '|'.join(detail),
        'reduce_type': reduce_type,
        'freight_id': int(opts['freight_id']),
        'mobile': mobile,
        'commit': False,
        'start_sale_type': 1,
        'presell_type': 0,
        'standard_brand_id': int(opts['brand_id']),
        'product_format_new': json.dumps(fmt, ensure_ascii=False),
        'specs': specs,
        'spec_prices': json.dumps(prices, ensure_ascii=False),
        'spec_pic': spec_pic,
    }
    day = _delivery_delay_day(job.get('shipping'), rule)
    if day is not None:
        payload['delivery_delay_day'] = day
    if main_3_4:
        payload['main_image_three_to_four'] = '|'.join(main_3_4)
    if white_bg:
        payload['white_back_ground_pic_url'] = white_bg[0]
    after_sale = _after_sale(rule)
    if after_sale:
        payload['after_sale_service'] = after_sale
    if opts.get('outer_product_id'):
        payload['outer_product_id'] = str(opts['outer_product_id'])
    if opts.get('size_info_template_id'):
        payload['size_info_template_id'] = int(opts['size_info_template_id'])
    if not payload['category_leaf_id']:
        raise PayloadError('缺 category_leaf_id')
    return payload


def build_size_template(job, category, rule, style_key):
    """Build /product/createComponentTemplateV2 payload from job.size_rows; None when there is no size data."""
    rows = job.get('size_rows') or {}
    if not rows or not any(any(v for v in vals) for vals in rows.values()):
        return None
    dims = (category.get('size_table') or {}).get('basic_dimensions') or []
    width = max(len(v) for v in rows.values())
    if len(dims) < width:
        raise PayloadError(f'类目尺码表基本维度不足：需要 {width} 维，类目只有 {dims}')
    selected = list(dims[:width])
    name = f'{style_key} 尺码表'
    config = [{'size': size, 'specMap': {selected[i]: (vals[i] if i < len(vals) else '')
                                         for i in range(width)}} for size, vals in rows.items()]
    front = {
        'title': '尺码表',
        'desc': '',
        'tempName': name,
        'configTable': config,
        'selectedSpecs': selected,
        'specOptions': list((category.get('size_table') or {}).get('useful_dimensions') or selected),
        'selectedSize': list(rows.keys()),
    }
    sub_type = ((rule or {}).get('component_template_rule') or {}).get('support_template_sub_type') or 'clothing'
    return {
        'template_type': 'size_info',
        'template_sub_type': sub_type,
        'template_name': name,
        'component_front_data': json.dumps(front, ensure_ascii=False),
        'shareable': False,
        'category_id': int(category['category_id']),
    }


_TEMPLATE_ID_KEYS = ('template_id', 'templateId', 'component_template_id', 'componentTemplateId', 'id')
_RESERVED_RESPONSE_KEYS = {
    'code', 'status', 'status_code', 'success', 'ok', 'errno', 'error_code', 'message', 'msg', 'sub_code', 'sub_msg',
}


def _positive_id(value):
    """Return a positive-integer id as text; reject bool, zero, negatives and non-digit strings."""
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return str(value) if value > 0 else None
    if isinstance(value, str):
        text = value.strip()
        if re.fullmatch(r'[1-9]\d*', text):
            return text
    return None


def extract_template_id(data):
    if isinstance(data, bool):
        raise PayloadError(f'创建尺码模板返回异常：{data!r}')
    positive = _positive_id(data)
    if positive is not None:
        return positive
    if isinstance(data, dict):
        def from_mapping(mapping):
            for key in _TEMPLATE_ID_KEYS:
                if key in mapping:
                    found = _positive_id(mapping.get(key))
                    if found is not None:
                        return found
            for key in ('data', 'result'):
                nested = mapping.get(key)
                if isinstance(nested, dict):
                    found = from_mapping(nested)
                    if found is not None:
                        return found
            for key, value in mapping.items():
                lowered = str(key).lower()
                if lowered in _RESERVED_RESPONSE_KEYS:
                    continue
                if 'template' in lowered or lowered == 'id':
                    found = _positive_id(value)
                    if found is not None:
                        return found
            return None
        found = from_mapping(data)
        if found is not None:
            return found
    raise PayloadError(f'创建尺码模板未返回模板 id：{str(data)[:200]}')
