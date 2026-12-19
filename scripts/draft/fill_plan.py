#!/usr/bin/env python3
"""Turn confirmed Base facts + live category rules into job v2, render the Playwright fill script, and compare readback.

Offline only. The browser part is doudian_fill.js, run through the Playwright MCP.
"""
import argparse
import json
import math
import re
from pathlib import Path

JS_TEMPLATE = Path(__file__).resolve().with_name('doudian_fill.js')
# 常见尺码从小到大；ERP 实际有几档用几档，未知尺码排在常见尺码之后按自然序处理。
SIZE_ORDER = ('XXXS', 'XXS', 'XS', 'S', 'M', 'L', 'XL', 'XXL', 'XXXL', '4XL', '5XL', '6XL')
# Source name -> the platform's standard name, only where it is the single equivalent candidate.
ALIASES = {'氨纶': '聚氨酯弹性纤维（氨纶）', '休闲风': '休闲'}
SELECT_KINDS = ('single', 'multi', 'search')
THICKNESS_DEFAULT = '常规款'
REMARK_TEMPLATE = '卡码往小拍'
# 搜索框字段：值不在抓取字典里也照填，平台会按输入弹出候选（品牌由平台自动带出）。
SEARCH_FIELDS = {'品牌'}
# 允许在正常入口新建选项的字段：值不在字典里时带 create 标记，由脚本点「新建」选项。
CREATE_FIELDS = {'适用年龄', '适用季节'}


def size_sort_key(size):
    s = str(size).strip().upper()
    if s in SIZE_ORDER:
        return (0, SIZE_ORDER.index(s), 0, '')
    if re.fullmatch(r'\d+(?:\.\d+)?', s):
        return (1, 0, float(s), '')
    return (2, 0, 0, s)


def thickness_default_available(category):
    prop = next((p for p in category['properties'] if p['name'] == '厚度'), None)
    return bool(prop) and THICKNESS_DEFAULT in {o['name'] for o in prop.get('options') or []}


def spec_dimensions(category):
    """颜色/尺码两个维度的实际字段名；维度缺失或选项为空（抓取注入的空维度）都不支持批量上品。"""
    dims = {d['name']: d for d in (category.get('spec') or {}).get('dimensions', [])}
    color = next((n for n in dims if '颜色' in n), None)
    size = next((n for n in dims if '尺码' in n), None)
    if not color or not size or not dims[color].get('values') or not dims[size].get('values'):
        raise ValueError(f"类目不支持颜色×尺码规格：{' > '.join(category.get('path') or [])}")
    return {'color': dims[color], 'size': dims[size]}


def build_job(style, category):
    facts = {k: v['value'] for k, v in style['facts'].items()}
    fields, clear, gaps = [], [], []
    material = []
    dims = spec_dimensions(category)

    def gap(field, reason):
        gaps.append({'field': field, 'reason': reason})

    for prop in category['properties']:
        name, kind = prop['name'], prop['input']
        value = facts.get(name)
        if value is None:
            if kind in SELECT_KINDS:
                clear.append(name)
            continue
        if kind == 'composition':
            parts = value.get('面料') if isinstance(value, dict) else None
            if parts:
                material = [[p['name'], str(p['percent'])] for p in parts]
            else:
                gap(name, '成分结构不是 {"面料": [...]}')
        elif kind == 'text':
            fields.append({'label': name, 'kind': kind, 'values': [str(value)]})
        elif kind in SELECT_KINDS:
            options = {o['name'] for o in prop.get('options') or []}
            raw = value if isinstance(value, list) else [value]
            # 来源名与平台标准名不同：只有该字段确实有标准名选项时才替换（氨纶→聚氨酯弹性纤维（氨纶）、休闲风→休闲）
            values = [ALIASES.get(v, v) if v not in options and ALIASES.get(v) in options else v for v in raw]
            missing = [v for v in values if v not in options]
            if not missing and (kind == 'multi' or len(values) == 1):
                fields.append({'label': name, 'kind': kind, 'values': values})
            elif missing and name in SEARCH_FIELDS and kind == 'search' and len(values) == 1:
                fields.append({'label': name, 'kind': kind, 'values': values, 'search': True})
            elif missing and name in CREATE_FIELDS and prop.get('allow_custom'):
                fields.append({'label': name, 'kind': kind, 'values': values, 'create': True})
            else:
                gap(name, f'字典内无精确选项：{missing or values}')
        else:
            gap(name, f'控件类型未适配：{kind}')

    if thickness_default_available(category) and '厚度' not in facts:  # 厚度 always needs a human; unconfirmed -> platform default 常规款
        fields.append({'label': '厚度', 'kind': 'single', 'values': [THICKNESS_DEFAULT]})
        clear[:] = [c for c in clear if c != '厚度']

    colors = list(dict.fromkeys(str(s['spec'].get('颜色', '')).strip() for s in style['skus']))
    if not colors:
        raise ValueError('没有 SKU，无法生成 job')
    if '' in colors:
        raise ValueError('SKU 缺颜色')
    groups = {v['name']: v.get('group', '') for v in dims['color'].get('values', [])}
    limits = (category.get('spec') or {}).get('limits') or {}
    can_add_custom = bool(dims['color'].get('allow_custom')) and not bool(limits.get('disable_add'))
    color_groups, custom_colors = {}, []
    for color in colors:
        color_groups[color] = groups.get(color, '')
        if color in groups:
            continue
        if '/' in color and can_add_custom:  # 双色拼接：平台无组合标准色，按自定义规格值新建
            custom_colors.append(color)
            continue
        gap(f'颜色:{color}', '字典内无该颜色')
    seen = set()
    skus = []
    for s in style['skus']:
        color, size = str(s['spec'].get('颜色', '')).strip(), str(s['spec'].get('尺码', '')).strip()
        if not size:
            raise ValueError('SKU 缺尺码')
        if (color, size) in seen:
            raise ValueError(f'SKU 重复：{color}/{size}')
        seen.add((color, size))
        skus.append({'color': color, 'size': size, 'code': s['merchant_code'],
                     'price': facts.get('草稿价', ''), 'stock': facts.get('初始库存', '')})
    skus.sort(key=lambda s: (colors.index(s['color']), size_sort_key(s['size'])))

    def range_pair(value):
        """Return [low, high] for a positive, increasing numeric two-end range; None when malformed."""
        if isinstance(value, dict):
            low, high = value.get('最小'), value.get('最大')
        elif isinstance(value, (list, tuple)) and len(value) == 2:
            low, high = value
        else:
            return None
        nums = []
        for item in (low, high):
            if isinstance(item, bool) or not isinstance(item, (int, float)) or not math.isfinite(item):
                return None
            if item <= 0:
                return None
            nums.append(item)
        return nums if nums[0] < nums[1] else None

    height_raw = facts.get('身高')
    height = range_pair(height_raw)
    weights_raw = facts.get('体重区间')
    weights = weights_raw if isinstance(weights_raw, dict) else {}
    size_rows, size_remarks = {}, {}
    for size in dict.fromkeys(sku['size'] for sku in skus):
        weight_raw = weights.get(size) if weights else None
        weight = range_pair(weight_raw) if weight_raw is not None else None
        if weight is None:
            if weight_raw is not None:
                gap(f'体重区间:{size}', '体重区间不是有效的递增数值区间')
            elif weights_raw is not None and not isinstance(weights_raw, dict):
                gap(f'体重区间:{size}', '体重区间不是按尺码映射的结构')
            else:
                gap(f'体重区间:{size}', '本款售卖尺码缺体重来源')
        if height is None:
            if height_raw is not None:
                gap(f'身高:{size}', '身高不是有效的递增数值区间')
            else:
                gap(f'身高:{size}', '缺身高来源')
        if weight:
            size_remarks[size] = f'{weight[0]}-{weight[1]}斤 {REMARK_TEMPLATE}'
        size_rows[size] = [f'{height[0]}~{height[1]}' if height else '',
                           f'{weight[0]}~{weight[1]}' if weight else '']

    shipping_raw = facts.get('首次上新现货发货时间')
    hours = shipping_raw.get('小时') if isinstance(shipping_raw, dict) else None
    if hours in (None, ''):
        gap('首次上新现货发货时间', '缺现货发货时间来源')
        shipping = None
    elif isinstance(hours, bool) or not isinstance(hours, (int, float)) or not math.isfinite(hours) \
            or not float(hours).is_integer() or hours < 0:
        gap('首次上新现货发货时间', f'现货发货时间不是非负整数小时：{hours!r}')
        shipping = None
    else:
        shipping = f'{int(hours)}小时'
    return {'job_version': 2, 'style_key': style['style_key'], 'colors': colors, 'color_groups': color_groups,
            'color_group_map': groups, 'custom_colors': custom_colors,
            'spec_dims': {'color': dims['color']['name'], 'size': dims['size']['name']},
            'material': material, 'fields': fields,
            'clear': clear, 'skus': skus, 'size_rows': size_rows, 'size_remarks': size_remarks,
            'shipping': shipping, 'images': {'main': [], 'detail': []},
            'fulfillment': {'stock_count': '付款减库存', 'status': '下架'}, 'gaps': gaps}


def _actual(kind, got):
    return got.get('inp', []) if kind == 'text' else got.get('sel', [])


def compare(job, readback):
    """Every difference between the job and one DOM readback. Empty list means the page matches the sources."""
    diffs = []

    def check(field, expected, actual):
        if expected != actual:
            diffs.append({'field': field, 'expected': expected, 'actual': actual})

    page = readback['fields']
    if job['material']:
        check('面料材质', job['material'], readback.get('composition', []))
    for f in job['fields']:
        check(f['label'], sorted(f['values']), sorted(_actual(f['kind'], page.get(f['label'], {}))))
    for label in job['clear']:
        check(label, [], page.get(label, {}).get('sel', []))

    want = {f"{s['color']}:{s['size']}": s for s in job['skus']}
    got = {f"{s.get('color', '')}:{s['size']}": s for s in readback['skus']}
    for key in list(want) + [k for k in got if k not in want]:
        expected, actual = want.get(key), got.get(key)
        if expected and actual:
            actual = {k: actual.get(k, '') for k in expected}
        check(f'SKU:{key}', expected, actual)

    got_remarks = readback.get('spec_remarks', {})
    for size, text in job.get('size_remarks', {}).items():
        check(f'规格备注:{size}', text, got_remarks.get(size, ''))
    # SKU 行顺序按颜色分别比：页面可能把颜色排在尺码之后，也可能按尺码分组，不假设全局顺序
    got_by_color = {}
    for s in readback['skus']:
        if f"{s.get('color', '')}:{s['size']}" in want:
            got_by_color.setdefault(s.get('color', ''), []).append(s['size'])
    for color in job['colors']:
        expected = [s['size'] for s in job['skus']
                    if s['color'] == color and s['size'] in got_by_color.get(color, [])]
        label = 'SKU顺序' if len(job['colors']) == 1 else f'SKU顺序:{color}'
        check(label, expected, got_by_color.get(color, []))

    # 颜色按集合比（页面上颜色的 chip 位置不可控），尺码按 job 顺序比
    check('颜色集合', sorted(job['colors']), sorted({s.get('color', '') for s in readback['skus']}))
    want_sizes = list(dict.fromkeys(s['size'] for s in job['skus']))
    spec = readback.get('spec_remarks')
    if not isinstance(spec, dict):
        diffs.append({'field': '规格顺序', 'expected': want_sizes,
                      'actual': 'readback 缺 spec_remarks'})
    else:
        got_order = [k for k in spec if k in set(want_sizes)]
        check('规格顺序', want_sizes, got_order)

    rows = readback['size_rows']
    for size in list(job['size_rows']) + [s for s in rows if s not in job['size_rows']]:
        expected, actual = job['size_rows'].get(size), rows.get(size)
        if expected and actual:  # measures without a source must stay empty
            expected = expected + [''] * (len(actual) - len(expected))
        check(f'尺码表:{size}', expected, actual)
    # job rows are built in SIZE_ORDER; rows that are missing or extra are already reported above
    check('尺码表顺序', [s for s in job['size_rows'] if s in rows], [s for s in rows if s in job['size_rows']])

    if job['shipping']:
        check('现货发货时间', [job['shipping']], page.get('现货发货时间', {}).get('chk', []))
    for key, label in (('stock_count', '订单库存计数'), ('status', '商品状态')):
        value = (job.get('fulfillment') or {}).get(key)
        if value:
            check(label, [value], page.get(label, {}).get('chk', []))
    for key, label in (('main', '主图'), ('detail', '商品详情')):
        if job['images'][key]:
            check(label, len(job['images'][key]), readback.get(f'{key}_count'))
    return diffs


def render(job, mode, url_part):
    """Return the function source for browser_run_code_unsafe. mode: read (no writes) | fill (writes, never saves) | clear (清空 JOB.clear 并回读，保存前最后一步)."""
    if mode not in ('read', 'fill', 'clear'):
        raise ValueError(f'未知模式：{mode}')
    if job.get('job_version') != 2:
        raise ValueError('旧版 job，请重新 build')
    args = {'__JOB__': job, '__MODE__': mode, '__URL_PART__': url_part}
    code = JS_TEMPLATE.read_text(encoding='utf-8')
    mapping = {placeholder: json.dumps(value, ensure_ascii=False) for placeholder, value in args.items()}
    return re.sub(r'__JOB__|__MODE__|__URL_PART__', lambda match: mapping[match.group(0)], code)


def _load(path):
    return json.loads(Path(path).read_text(encoding='utf-8'))


def main():
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest='action', required=True)
    p = sub.add_parser('build', help='生成 job.json')
    p.add_argument('--style', required=True, help='load_confirmed 输出的单款 JSON')
    p.add_argument('--category', required=True, help='类目字典 categories/<id>.json')
    p.add_argument('--images', help='JSON: {"main": [绝对路径], "detail": [绝对路径]}')
    p.add_argument('--output', required=True)
    p = sub.add_parser('render', help='生成可交给 Playwright 执行的脚本')
    p.add_argument('--job', required=True)
    p.add_argument('--mode', required=True, choices=['read', 'fill', 'clear'])
    p.add_argument('--url-part', required=True, help='目标标签页 URL 必须包含的片段，须唯一匹配')
    p.add_argument('--output', required=True)
    p = sub.add_parser('compare', help='比对回读结果')
    p.add_argument('--job', required=True)
    p.add_argument('--readback', required=True)
    a = parser.parse_args()
    if a.action == 'build':
        job = build_job(_load(a.style), _load(a.category))
        if a.images:
            job['images'] = _load(a.images)
        Path(a.output).write_text(json.dumps(job, ensure_ascii=False, indent=1), encoding='utf-8')
        print(json.dumps({'fields': len(job['fields']), 'clear': job['clear'], 'gaps': job['gaps']}, ensure_ascii=False))
    elif a.action == 'render':
        Path(a.output).write_text(render(_load(a.job), a.mode, a.url_part), encoding='utf-8')
        print(json.dumps({'output': a.output, 'mode': a.mode}, ensure_ascii=False))
    else:
        diffs = compare(_load(a.job), _load(a.readback))
        print(json.dumps({'match': not diffs, 'diffs': diffs}, ensure_ascii=False))


if __name__ == '__main__':
    main()
