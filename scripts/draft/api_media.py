#!/usr/bin/env python3
"""Resolve F/02_图片处理/01_识别/media-plan.json into absolute local image paths for the API draft pipeline."""
from __future__ import annotations

import sys
from pathlib import Path

_PREP = Path(__file__).resolve().parents[1] / 'prep'
if str(_PREP) not in sys.path:
    sys.path.insert(0, str(_PREP))
from core.media_plan import match_spec_by_color  # noqa: E402

IMAGE_EXTS = ('.jpg', '.jpeg', '.png')


class MediaError(ValueError):
    pass


def _resolve_item_simple(folder: Path, item) -> Path:
    raw = item.get('path') if isinstance(item, dict) else item
    if not raw:
        raise MediaError(f'图片项缺少 path：{item!r}')
    p = Path(raw)
    if not p.is_absolute():
        p = folder / p
    return p.resolve()


def _resolve_item(folder: Path, item, facts: dict) -> Path:
    if isinstance(item, dict) and item.get('src') == 'b_stage':
        role = item.get('role') or '售后图'
        field = item.get('by_field') or '包邮'
        mapping = item.get('map') or {}
        value = (facts or {}).get(field)
        if isinstance(value, list):
            value = value[0] if value else ''
        fname = mapping.get(str(value)) if value not in (None, '') else None
        if not fname:
            raise MediaError(f'{role}无法确定：字段「{field}」={value!r}')
        common = folder.resolve().parent / '_通用图' / role / fname
        if not common.is_file():
            raise MediaError(f'{role}不存在：{common}（售后图无兜底）')
        return common.resolve()
    return _resolve_item_simple(folder, item)


def _spec_dir(folder: Path) -> Path:
    return folder / '03_成图' / '规格图'


def resolve_media(folder, plan, facts, colors):
    """Return {'main','main_3_4','detail','white_bg','spec_by_color'} with absolute paths (strings)."""
    folder = Path(folder)
    facts = facts or {}
    colors = list(colors or [])

    def listed(key):
        out = []
        for item in plan.get(key) or []:
            p = _resolve_item(folder, item, facts)
            out.append(str(p))
        return out

    detail = listed('detail')
    care = []
    for item in plan.get('care') or []:
        p = str(_resolve_item(folder, item, facts))
        care.append(p)
        if p not in detail:
            detail.append(p)

    spec = {}
    if isinstance(plan.get('spec_by_color'), dict):
        for color, item in plan['spec_by_color'].items():
            spec[color] = str(_resolve_item(folder, item, facts))
    else:
        spec_dir = _spec_dir(folder)
        files = sorted(str(p) for p in spec_dir.rglob('*')
                       if p.is_file() and p.suffix.lower() in IMAGE_EXTS) if spec_dir.is_dir() else []
        mapping, _gaps = match_spec_by_color(files, colors)
        spec = {color: str(Path(p).resolve()) for color, p in mapping.items()}

    return {
        'main': listed('main'),
        'main_3_4': listed('main_3_4'),
        'detail': detail,
        'white_bg': listed('white_bg'),
        'spec_by_color': spec,
        'care': care,
    }
