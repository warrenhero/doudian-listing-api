#!/usr/bin/env python3
"""上传前的图片规格校验：主图/白底图/水洗标必须 1:1，主图3:4/细节图3:4/模特尺码图3:4 必须 3:4，
商详必须落在平台限制内。

`images.main_3_4` 是提前备好的 3:4 成品（`03_成图/主图3x4/`），缺图时只跳过该槽位并告警，
不要点页面里的「从1:1主图智能裁剪」。`detail_3_4`、`model_size_3_4`、`wash_label` 是归档件，
按整理规则暂不上传，但传进来时仍按本表校验。

离线只读。B 段上传前先跑一次，`ok=false` 就停下报告，不要带着不合规的图去点保存
（2026-12-04 实测：5 张 3:2 原片当主图上传，只落地 3 张，平台提示「3张图片比例不符合要求」）。
"""
import argparse
import json
from pathlib import Path

from PIL import Image

# 主图/白底图/规格图：平台按 1:1 展示；主图3:4 按 3:4 展示。比例偏差超过 1% 视为不合规。
RATIO_TOLERANCE = 0.01
# 商详图：宽度 620–1290，高度 ≤2000。
DETAIL_WIDTH = (620, 1290)
DETAIL_MAX_HEIGHT = 2000
# 素材中心单图上传限制（/material/uploadImageSync 文档：单张 < 3MiB），所有上转图片统一受此约束。
MATERIAL_MAX_BYTES = 3 * 1024 * 1024
SQUARE_ROLES = ('main', 'white_bg', 'wash_label')
RATIO_ROLES = {'main_3_4': (3, 4), 'detail_3_4': (3, 4), 'model_size_3_4': (3, 4)}


def _format_mib(size):
    text = f'{size / (1024 * 1024):.2f}'.rstrip('0').rstrip('.')
    return f'{text or "0"}MiB'


def _check_size(path, role):
    size = path.stat().st_size
    if size >= MATERIAL_MAX_BYTES:
        return [{'role': role, 'path': str(path),
                 'issue': f'文件 {_format_mib(size)} 不满足素材中心单张 <3MiB 上限'}]
    return []


def _check_ratio(path, role, want):
    with Image.open(path) as im:
        w, h = im.size
    if not w or not h:
        return [{'role': role, 'path': str(path), 'issue': '读不到尺寸'}]
    target = want[0] / want[1]
    if abs(w / h - target) / target > RATIO_TOLERANCE:
        label = '1:1' if want == (1, 1) else f'{want[0]}:{want[1]}'
        return [{'role': role, 'path': str(path), 'issue': f'非 {label}（{w}x{h}）'}]
    return []


def _check_detail(path):
    with Image.open(path) as im:
        w, h = im.size
    issues = []
    if not (DETAIL_WIDTH[0] <= w <= DETAIL_WIDTH[1]):
        issues.append(f'宽度 {w} 不在 {DETAIL_WIDTH[0]}–{DETAIL_WIDTH[1]}')
    if h > DETAIL_MAX_HEIGHT:
        issues.append(f'高度 {h} 超过 {DETAIL_MAX_HEIGHT}')
    return issues


def check(job):
    images = job.get('images') or {}
    spec_by_color = images.get('spec_by_color') or {}
    issues, checked = [], 0
    for role, paths in images.items():
        if role == 'spec_by_color':
            continue
        for raw in paths or []:
            path = Path(raw)
            if not path.is_file():
                issues.append({'role': role, 'path': raw, 'issue': '文件不存在'})
                continue
            checked += 1
            try:
                if role in SQUARE_ROLES:
                    found = _check_ratio(path, role, (1, 1))
                elif role in RATIO_ROLES:
                    found = _check_ratio(path, role, RATIO_ROLES[role])
                elif role == 'detail':
                    found = [{'role': role, 'path': raw, 'issue': x} for x in _check_detail(path)]
                else:
                    found = []
                found = found + _check_size(path, role)
            except Exception as e:  # 损坏的图片也当作不合规，别让上传环节才发现
                found = [{'role': role, 'path': raw, 'issue': f'打不开：{e}'}]
            issues.extend(found)
    # 规格图按颜色一色一张，平台按 1:1 展示。旧 job 没有该字段时整段跳过；
    # 新 job 带空映射（本款没放规格图）也要逐色报缺，不能整体放过。
    if 'spec_by_color' in images:
        for color, raw in spec_by_color.items():
            path = Path(raw)
            if not path.is_file():
                issues.append({'role': f'spec:{color}', 'path': raw, 'issue': '文件不存在'})
                continue
            checked += 1
            try:
                issues.extend(_check_ratio(path, f'spec:{color}', (1, 1)))
                issues.extend(_check_size(path, f'spec:{color}'))
            except Exception as e:
                issues.append({'role': f'spec:{color}', 'path': raw, 'issue': f'打不开：{e}'})
        issues.extend({'role': 'spec', 'path': '', 'issue': f'规格图缺 {color}'}
                      for color in job.get('colors') or [] if color not in spec_by_color)
    counts = {role: len(paths or []) for role, paths in images.items() if role != 'spec_by_color'}
    if 'spec_by_color' in images:
        counts['spec_by_color'] = len(spec_by_color)
    return {
        'ok': not issues,
        'checked': checked,
        'counts': counts,
        'issues': issues,
    }


def main():
    ap = argparse.ArgumentParser(description='上传前校验图片比例与尺寸')
    ap.add_argument('--job', required=True, help='fill_plan build 输出的 job.json')
    ap.add_argument('--output', help='结果写到该文件，默认打印到 stdout')
    args = ap.parse_args()
    job = json.loads(Path(args.job).read_text(encoding='utf-8'))
    result = check(job)
    text = json.dumps(result, ensure_ascii=False, indent=1)
    if args.output:
        Path(args.output).write_text(text, encoding='utf-8')
    print(text)


if __name__ == '__main__':
    main()
