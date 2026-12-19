#!/usr/bin/env python3
"""B 段 API 上品编排：Base 已确认资料 -> job/素材/尺码表 -> /product/addV2 草稿 -> 回读比对 -> Base 写回。

用法：
  python scripts/draft/api_draft.py --style-code <款式编码> --folder <款目录>
      [--base-token T] [--allow-rerun] [--dry-run]

只建草稿（commit=false），不发布、不提交审核、不改正式商品；已有草稿时不删不改，直接阻塞。
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
import time
from pathlib import Path

_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))
_PREP = _HERE.parent / 'prep'
if str(_PREP) not in sys.path:
    sys.path.insert(0, str(_PREP))

import api_compare  # noqa: E402
import api_media  # noqa: E402
import api_payload  # noqa: E402
import base_gateway  # noqa: E402
import base_input  # noqa: E402
import base_update  # noqa: E402
import base_writeback  # noqa: E402
import check_images  # noqa: E402
import doudian_cli  # noqa: E402
import fill_plan  # noqa: E402
import live_category  # noqa: E402
import material_upload  # noqa: E402
import resolve_base  # noqa: E402
from core import live_catalog  # noqa: E402
from doudian_cli import CliError, error_text  # noqa: E402

SKILL_ROOT = _HERE.parents[1]
IDENTIFY_REL = Path('02_图片处理') / '01_识别'
LOG_REL = Path('05_日志')
DEFAULT_CONFIG = {'mobile': '', 'freight_template_id': None}
STATE_LOCK_TIMEOUT = 10.0
IMAGE_ROLES = ('main', 'main_3_4', 'detail', 'white_bg')


SETUP_HINT = '请先运行 python scripts/draft/setup_credentials.py（或双击 配置抖店凭据.bat）在本机页面填写开放平台凭据'


class DraftError(RuntimeError):
    pass


def _cli_msg(exc):
    msg = error_text(exc)
    if getattr(exc, 'exit_code', None) == 3:
        return f'{msg}；{SETUP_HINT}'
    return msg


def _err_msg(exc):
    return _cli_msg(exc) if isinstance(exc, CliError) else str(exc)


def _load_config():
    path = SKILL_ROOT / 'resources' / 'config' / 'doudian-api.json'
    try:
        data = json.loads(path.read_text(encoding='utf-8'))
    except FileNotFoundError:
        data = {}
    except ValueError as exc:
        raise DraftError(f'配置文件不是合法 JSON：{path}: {exc}') from exc
    if not isinstance(data, dict):
        raise DraftError(f'配置文件结构异常：{path}')
    return {**DEFAULT_CONFIG, **data}


def _resolve_token(explicit, style_code, folder):
    if explicit:
        return explicit
    path = Path(os.environ.get('ANGE_BINDING_FILE') or Path.home() / '.doudian-listing-prep' / 'binding.json')
    try:
        data = json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError) as exc:
        raise DraftError(f'没有找到 Base 绑定：请先运行 bootstrap.py --style-code {style_code} --folder {folder}') from exc
    token, _source, _url = resolve_base._resolve(data, None, style_code, str(folder))
    if not token:
        raise DraftError(f'没有找到该款的 Base：请先运行 bootstrap.py --style-code {style_code} --folder {folder}')
    return token


def _norm_path(text):
    return re.sub(r'\s*>\s*', ' > ', str(text or '').strip())


def resolve_category_id(style, catalog):
    fact = (style.get('facts') or {}).get('类目')
    raw = fact.get('value') if isinstance(fact, dict) else None
    if isinstance(raw, int):
        return raw
    text = str(raw or '').strip()
    if text.isdigit():
        return int(text)
    path = _norm_path(style.get('category'))
    if not path:
        raise DraftError('缺类目：Base 类目字段与款字段「类目」均为空')
    cid = catalog.resolve_path(path)
    if cid is None:
        raise DraftError(f'无法从平台类目树唯一确定类目 ID：{path}（命中 0 个）')
    return int(cid)


def _read_plan(folder):
    path = folder / IDENTIFY_REL / 'media-plan.json'
    try:
        plan = json.loads(path.read_text(encoding='utf-8'))
    except FileNotFoundError as exc:
        raise DraftError(f'缺 media-plan.json：{path}（先跑 scripts/prep/cli/plan_media.py）') from exc
    except ValueError as exc:
        raise DraftError(f'media-plan.json 不是合法 JSON：{path}') from exc
    if not isinstance(plan, dict):
        raise DraftError(f'media-plan.json 结构异常：{path}')
    return plan


def _placeholder_url(path):
    digest = hashlib.sha256(str(path).encode('utf-8')).hexdigest()[:16]
    return f'https://dry-run.invalid/ecom-shop-material/placeholder_{digest}.jpg'


def _sha256(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(1 << 20), b''):
            h.update(chunk)
    return h.hexdigest()


def _materialize(images, url_for):
    out = {}
    for role in IMAGE_ROLES:
        out[role] = [url_for(p) for p in images.get(role) or []]
    out['spec_by_color'] = {color: url_for(p) for color, p in (images.get('spec_by_color') or {}).items()}
    return out


def _load_state(path):
    try:
        data = json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _save_state(path, data):
    with base_gateway.exclusive_file_lock(path, timeout=STATE_LOCK_TIMEOUT):
        base_gateway.atomic_write_text(Path(path), json.dumps(data, ensure_ascii=False, indent=2))


def _size_template_id(cli, job, category, rule, style_code, state_path, failed, dry_run):
    state = _load_state(state_path)
    templates = state.get('size_templates') if isinstance(state.get('size_templates'), dict) else {}
    if templates.get(style_code):
        return str(templates[style_code])
    try:
        tpl = api_payload.build_size_template(job, category, rule, style_code)
        if tpl is None or dry_run:
            return None
        data = cli.api('POST', '/product/createComponentTemplateV2', tpl)
        template_id = api_payload.extract_template_id(data)
    except (CliError, api_payload.PayloadError) as exc:
        failed.append({'field': '尺码表', 'error': _err_msg(exc)})
        return None
    except Exception as exc:
        failed.append({'field': '尺码表', 'error': f'尺码表数据异常：{exc}'})
        return None
    try:
        with base_gateway.exclusive_file_lock(state_path, timeout=STATE_LOCK_TIMEOUT):
            latest = _load_state(state_path)
            templates = latest.get('size_templates') if isinstance(latest.get('size_templates'), dict) else {}
            templates[style_code] = template_id
            latest['size_templates'] = templates
            _save_state(state_path, latest)
    except Exception as exc:
        failed.append({'field': '尺码表', 'error': f'尺码表缓存写入失败：{exc}'})
    return template_id


def _brand_id(cli, brand, cid):
    if not str(brand or '').strip():
        return api_payload.pick_brand_id(brand, {})
    if str(brand).strip() == '无品牌':
        return api_payload.pick_brand_id('无品牌', {})
    data = cli.api('POST', '/brand/list', {'category_id': int(cid), 'query': str(brand)})
    return api_payload.pick_brand_id(brand, data)


def _freight_id(cli, facts, config):
    value = facts.get('包邮')
    if isinstance(value, list):
        value = value[0] if value else ''
    if value is None or str(value).strip() == '':
        raise DraftError('缺款字段「包邮」，无法确定运费模板')
    if str(value).strip() == '包邮':
        return 0
    raw = config.get('freight_template_id')
    if raw in (None, ''):
        raise DraftError('本款不包邮，但 resources/config/doudian-api.json 未配置 freight_template_id')
    try:
        fid = int(raw)
    except (TypeError, ValueError) as exc:
        raise DraftError(f'freight_template_id 配置不是整数：{raw!r}') from exc
    ids = _freight_template_ids(cli)
    if fid not in ids:
        raise DraftError(f'运费模板 {fid} 不在店铺模板列表：{ids}')
    return fid


def _freight_template_ids(cli):
    ids = []
    page, size = 0, 100
    while page < 50:
        data = cli.api('GET', '/freightTemplate/list', {'page': page, 'size': size})
        items = (data or {}).get('List') or []
        if not isinstance(items, list) or not items:
            break
        for item in items:
            tpl = item.get('template') if isinstance(item, dict) else None
            if isinstance(tpl, dict) and tpl.get('id') is not None:
                ids.append(int(tpl['id']))
        try:
            total = int((data or {}).get('Count'))
        except (TypeError, ValueError):
            total = None
        if len(items) < size or (total is not None and len(ids) >= total):
            break
        page += 1
    return ids


def _extract_product_id(data):
    if isinstance(data, bool):
        raise DraftError(f'addV2 返回结构异常：{data!r}')
    if isinstance(data, int):
        return str(data)
    if isinstance(data, str) and data.isdigit():
        return data
    if isinstance(data, dict):
        for key in ('product_id', 'product_id_str', 'id'):
            value = data.get(key)
            if value not in (None, '') and str(value).isdigit():
                return str(value)
    raise DraftError(f'addV2 未返回 product_id：{str(data)[:200]}')


def _format_diffs(diffs):
    parts = []
    for d in diffs:
        exp = json.dumps(d.get('expected'), ensure_ascii=False)
        act = json.dumps(d.get('actual'), ensure_ascii=False)
        parts.append(f"{d.get('field')}:期望 {exp[:80]} 实际 {act[:80]}")
    return '；'.join(parts)[:500]


def _guard_draft(cli, draft_id, block):
    try:
        detail = cli.api('POST', '/product/detail', {'product_id': str(draft_id), 'show_draft': 'true'})
    except CliError as exc:
        block(f'读取已有草稿失败：{_cli_msg(exc)}')
    except Exception as exc:
        block(f'读取已有草稿失败：{_err_msg(exc)}')
    if not isinstance(detail, dict):
        block(f'读取已有草稿返回异常，不删不改；请先在抖店后台处理该草稿（草稿ID={draft_id}）后再重跑')
    try:
        ds = int(detail.get('draft_status'))
    except (TypeError, ValueError):
        ds = None
    if ds == 2:
        block('已有草稿审核中（draft_status=2），不删不改')
    if ds in (1, 4):
        block(f'已有草稿（draft_status={ds}）：开放平台无公开的草稿删除接口，脚本不会自动删除；'
              f'请先在抖店后台处理该草稿（草稿ID={draft_id}）后再重跑')
    block(f"已有商品不是可重建草稿（status={detail.get('status')}, draft_status={ds}），不改正式商品")


def _write_log(folder, style_code, data):
    path = folder / LOG_REL / f'{style_code}.json'
    base_gateway.atomic_write_text(path, json.dumps(data, ensure_ascii=False, indent=2))
    return str(path)


def _is_ambiguous_add_error(exc):
    exit_code = exc.exit_code
    code = str(exc.code or '').lower()
    body = exc.body or {}
    sub_code = str(body.get('sub_code') or '').lower()
    body_code = str(body.get('code') or '')
    timeout = 'timeout' in code or 'timeout' in sub_code or body_code == '20001'
    if exit_code in (4, 5, 124):
        return True
    if exit_code in (None, 0, 1):
        if timeout:
            return True
        # 明确业务/权限/参数错误码才算确定失败；退出码 0/None 且输出不明、非 JSON、仅 ok=false 均按未知
        explicit_error = bool(exc.code or body.get('sub_code') or body.get('code'))
        if exit_code == 1:
            return False
        return not explicit_error
    return False


def run(style_code, folder, base_token=None, allow_rerun=False, dry_run=False, deps=None):
    deps = deps or {}
    folder = Path(folder).resolve()
    if not folder.is_dir():
        raise DraftError(f'款目录不存在：{folder}')
    started = time.monotonic()
    token = _resolve_token(base_token, style_code, folder)
    tables = base_input.CONTRACT['tables']
    read_rows = deps.get('read_rows', base_gateway.read_rows)
    load_styles = deps.get('load_styles')
    if load_styles is None:
        def load_styles(tok, tbs, code, rerun):
            return base_input.load_confirmed(tok, tbs, code, read_rows=read_rows, allow_rerun=rerun)
    try:
        styles = load_styles(token, tables, style_code, allow_rerun)
    except (base_input.NotConfirmed, ValueError, RuntimeError) as exc:
        raise DraftError(str(exc)) from exc
    style = next((s for s in styles if s.get('style_key') == style_code), None)
    if style is None:
        raise DraftError(f'批次 {style_code} 的已确认款里没有 {style_code}')
    product_rid = style.get('product_rid')
    cli = deps.get('cli') or doudian_cli.DoudianCli()
    catalog = deps.get('catalog') or live_catalog.LiveCatalog(
        cli=cli, cache_dir=deps.get('cache_dir'))
    updater = None if dry_run else (deps.get('updater') or base_update.BaseUpdater(token, tables['products']))
    config = deps.get('config') or _load_config()

    def block(reason):
        reason = str(reason)[:500]
        if not dry_run and updater is not None:
            try:
                base_writeback.mark_blocked(product_rid, reason, updater)
            except base_update.BaseUpdateError:
                pass
        raise DraftError(reason)

    warnings = []
    existing_draft = style.get('draft_id')
    if existing_draft:
        if dry_run:
            warnings.append(f'dry-run：存在已有草稿 {existing_draft}，不做删改')
        else:
            _guard_draft(cli, existing_draft, block)

    facts = {k: v.get('value') for k, v in (style.get('facts') or {}).items() if isinstance(v, dict)}
    try:
        cid = resolve_category_id(style, catalog)
        schema = catalog.schema(cid)
        rule = catalog.update_rule(cid)
        category = live_category.category_from_live(cid, schema, rule, path=style.get('category'))
        plan = _read_plan(folder)
        job = fill_plan.build_job(style, category)
        resolved = api_media.resolve_media(folder, plan, facts, job.get('colors') or [])
        job['images'] = {k: resolved[k] for k in ('main', 'main_3_4', 'detail', 'white_bg', 'spec_by_color')}
        checked = check_images.check(job)
        if not checked['ok']:
            issues = '；'.join(f"{i.get('role')}:{i.get('issue')}" for i in checked['issues'][:8])
            raise DraftError(f'图片校验未通过：{issues}')
    except DraftError as exc:
        block(str(exc))
    except live_catalog.LiveError as exc:
        block(f'读取平台类目/品牌信息失败：{exc}')
    except CliError as exc:
        block(f'读取平台类目/品牌信息失败：{_cli_msg(exc)}')
    except (ValueError, OSError, KeyError, TypeError, AttributeError, ArithmeticError) as exc:
        block(f'本地准备失败：{exc}')
    except Exception as exc:
        block(f'本地准备失败：{_err_msg(exc)}')

    skipped_skus = style.get('skipped_skus') or []
    skipped_facts = style.get('skipped_facts') or []
    if isinstance(skipped_skus, str):
        skipped_skus = [skipped_skus]
    if isinstance(skipped_facts, str):
        skipped_facts = [skipped_facts]
    gap_parts = [str(x) for x in skipped_skus]
    gap_parts += [str(x) for x in skipped_facts]
    for gap in job.get('gaps') or []:
        if isinstance(gap, dict):
            field, reason = gap.get('field'), gap.get('reason')
            gap_parts.append(f'{field}：{reason}' if field else str(reason))
        else:
            gap_parts.append(str(gap))
    if gap_parts:
        block('数据缺口阻塞：' + '；'.join(gap_parts))

    state_path = folder / IDENTIFY_REL / 'api-state.json'
    failed = []
    template_id = None
    try:
        brand = facts.get('品牌')
        if isinstance(brand, list):
            brand = brand[0] if brand else ''
        options = {
            'title': style.get('title') or '',
            'style_key': style_code,
            'category_leaf_id': cid,
            'brand_id': _brand_id(cli, brand, cid),
            'freight_id': _freight_id(cli, facts, config),
            'mobile': str(config.get('mobile') or ''),
        }
        pre_images = _materialize(job['images'], _placeholder_url)
        api_payload.build_payload(job, schema, rule, pre_images, options)
    except DraftError as exc:
        block(str(exc))
    except CliError as exc:
        block(f'读取平台类目/品牌信息失败：{_cli_msg(exc)}')
    except api_payload.PayloadError as exc:
        block(f'请求参数校验失败：{exc}')
    except (ValueError, KeyError, TypeError, AttributeError, ArithmeticError) as exc:
        block(f'请求参数校验失败：{exc}')
    except Exception as exc:
        block(f'请求参数校验失败：{_err_msg(exc)}')

    if dry_run:
        result = {
            'ok': True, 'dry_run': True, 'style_key': style_code, 'draft_id': None, 'base_state': None,
            'failed': [], 'diffs': [], 'warnings': warnings,
        }
        try:
            cli.api('POST', '/product/addV2', api_payload.build_payload(job, schema, rule, pre_images, options),
                    dry_run=True)
        except CliError as exc:
            raise DraftError(f'addV2 dry-run 失败：{_cli_msg(exc)}') from exc
        result['seconds'] = round(time.monotonic() - started, 1)
        log = {'style_key': style_code, 'dry_run': True, 'options': {
            'title_len': len(options['title']), 'category_leaf_id': cid, 'brand_id': options['brand_id'],
            'freight_id': options['freight_id']}, 'images': _describe_images(job['images']), 'warnings': warnings}
        result['log_path'] = _write_log(folder, style_code, log)
        return result

    product = {'record_id': product_rid, '草稿状态': style.get('draft_state') or '未开始',
               '草稿ID': style.get('draft_id') or ''}
    try:
        base_writeback.begin_fill(product, updater)
    except base_writeback.AlreadyFilled as exc:
        raise DraftError(str(exc)) from exc

    image_state_path = folder / IDENTIFY_REL / 'material-cache.json'
    uploader_factory = deps.get('uploader_factory')
    if uploader_factory is None:
        def uploader_factory(c, state_file):
            return material_upload.MaterialUploader(c, state_file)
    try:
        uploader = uploader_factory(cli, image_state_path)
        urls = _materialize(job['images'], uploader.url_for)
    except (material_upload.MaterialError, CliError, OSError) as exc:
        block(f'图片上传失败：{_err_msg(exc)}')
    except Exception as exc:
        block(f'图片上传失败：{_err_msg(exc)}')
    template_id = _size_template_id(cli, job, category, rule, style_code, state_path, failed, dry_run=False)
    if template_id:
        options['size_info_template_id'] = template_id
    try:
        payload = api_payload.build_payload(job, schema, rule, urls, options)
    except api_payload.PayloadError as exc:
        block(f'请求参数校验失败：{exc}')
    except (ValueError, KeyError, TypeError, AttributeError, ArithmeticError) as exc:
        block(f'请求参数校验失败：{exc}')
    except Exception as exc:
        block(f'请求参数校验失败：{_err_msg(exc)}')

    try:
        data = cli.api('POST', '/product/addV2', payload)
    except CliError as exc:
        # 网络/内部错误/超时/网关服务超时/退出码0但输出不明无法确认服务端是否已落草稿；确定失败才记阻塞
        ambiguous = _is_ambiguous_add_error(exc)
        if ambiguous:
            if updater is not None:
                try:
                    base_writeback.mark_unknown(product_rid, updater)
                except base_update.BaseUpdateError:
                    pass
            raise DraftError(f'addV2 结果未知（可能已创建草稿，请先只读核对草稿箱）：{_cli_msg(exc)}') from exc
        block(f'addV2 失败：{_cli_msg(exc)}')
    except Exception as exc:
        if updater is not None:
            try:
                base_writeback.mark_unknown(product_rid, updater)
            except base_update.BaseUpdateError:
                pass
        raise DraftError(f'addV2 结果未知（可能已创建草稿，请先只读核对草稿箱）：{_err_msg(exc)}') from exc
    try:
        draft_id = _extract_product_id(data)
    except DraftError as exc:
        if updater is not None:
            try:
                base_writeback.mark_unknown(product_rid, updater)
            except base_update.BaseUpdateError:
                pass
        raise DraftError(f'addV2 返回无法识别草稿ID（请先只读核对草稿箱）：{exc}') from exc

    try:
        updater(product_rid, {'草稿ID': draft_id})
    except base_update.BaseUpdateError as exc:
        raise DraftError(f'草稿已创建（product_id={draft_id}），但写回 Base 草稿ID 失败：{exc}') from exc

    diffs = []
    try:
        detail = cli.api('POST', '/product/detail', {'product_id': draft_id, 'show_draft': 'true'})
    except Exception as exc:
        failed.append({'field': '回读', 'error': _err_msg(exc)})
        detail = None
    if detail is not None:
        try:
            props = api_payload.normalize_schema(schema)
            by_name = {p.get('property_name'): p for p in props.values()}
            cleared = [int(by_name[label]['property_id']) for label in job.get('clear') or [] if label in by_name]
            diffs = api_compare.compare(payload, detail, cleared=cleared)
        except Exception as exc:
            failed.append({'field': '回读比对', 'error': _err_msg(exc)})
            diffs = []
            detail = None
    if detail is None:
        diff_summary = '未回读'
        if not failed:
            failed.append({'field': '回读', 'error': '未返回草稿详情'})
    else:
        diff_summary = '无差异' if not diffs else _format_diffs(diffs)
    seconds = round(time.monotonic() - started, 1)
    try:
        base_writeback.finish_result(product_rid, draft_id, diff_summary, seconds, failed, updater)
    except base_update.BaseUpdateError as exc:
        raise DraftError(f'草稿已保存（product_id={draft_id}），但写回 Base 结果失败：{exc}') from exc
    base_state = '草稿已保存' if not failed and not diffs and diff_summary in ('无差异', '', None) else '阻塞'
    result = {
        'ok': base_state == '草稿已保存', 'dry_run': False, 'style_key': style_code, 'draft_id': draft_id,
        'base_state': base_state, 'failed': failed, 'diffs': diffs, 'seconds': seconds, 'warnings': warnings,
    }
    log = {
        'style_key': style_code, 'dry_run': False, 'draft_id': draft_id, 'base_state': base_state,
        'seconds': seconds, 'diffs': diffs, 'failed': failed, 'warnings': warnings,
        'size_info_template_id': template_id, 'images': _describe_images(job['images']),
        'material_urls': {role: urls.get(role) for role in IMAGE_ROLES} | {'spec_by_color': urls.get('spec_by_color')},
        'plan_facts': {'包邮': facts.get('包邮')},
    }
    result['log_path'] = _write_log(folder, style_code, log)
    return result


def _describe_images(images):
    def one(path):
        return {'path': str(path), 'sha256': _sha256(path)}
    out = {role: [one(p) for p in images.get(role) or []] for role in IMAGE_ROLES}
    out['spec_by_color'] = {c: one(p) for c, p in (images.get('spec_by_color') or {}).items()}
    return out


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, 'reconfigure'):
            stream.reconfigure(encoding='utf-8')
    ap = argparse.ArgumentParser(description='B 段 API 建草稿（只保存草稿，不发布）')
    ap.add_argument('--style-code', required=True)
    ap.add_argument('--folder', required=True)
    ap.add_argument('--base-token')
    ap.add_argument('--allow-rerun', action='store_true', help='允许读取「草稿已保存/阻塞」的款')
    ap.add_argument('--dry-run', action='store_true', help='只校验并演练 addV2，不传素材、不写 Base、不创建草稿')
    args = ap.parse_args(argv)
    try:
        result = run(args.style_code, args.folder, base_token=args.base_token, allow_rerun=args.allow_rerun,
                     dry_run=args.dry_run)
    except (DraftError, CliError, base_update.BaseUpdateError) as exc:
        print(str(exc), file=sys.stderr)
        return 1
    print(json.dumps(result, ensure_ascii=False, default=str))
    return 0


if __name__ == '__main__':
    sys.exit(main())
