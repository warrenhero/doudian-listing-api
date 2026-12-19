"""Write draft state back to the customer Base products table. update(product_rid, fields) is injected by the caller."""


class AlreadyFilled(RuntimeError):
    pass


def _one(v):
    return v[0] if isinstance(v, list) and v else v


def begin_fill(product, update):
    """Start a new draft fill. Any existing draft id blocks; never auto-replay or continue it."""
    state = _one(product.get('草稿状态'))
    draft_id = product.get('草稿ID')
    if draft_id:
        raise AlreadyFilled(
            f'已有草稿ID={draft_id}，禁止重复填充；开放平台无公开草稿删除接口，请先在抖店后台处理该草稿后再重跑')
    if state == '未知':
        raise AlreadyFilled('草稿状态为未知：先只读恢复，不重放')
    if state in ('填充中', '草稿已保存'):
        raise AlreadyFilled(f'已有草稿状态（状态={state}），禁止重复填充')
    update(product['record_id'], {'草稿状态': '填充中', '阻塞原因': '', '字段差异摘要': ''})


def begin_update(product, update):
    """历史入口，已统一为不自动重放：行为与 begin_fill 一致，已有草稿ID一律拒绝。"""
    return begin_fill(product, update)


def finish_saved(product_rid, draft_id, diff_summary, seconds, update):
    update(product_rid, {'草稿状态': '草稿已保存', '草稿ID': draft_id, '字段差异摘要': diff_summary,
                         '耗时秒': seconds, '阻塞原因': ''})


def finish_result(product_rid, draft_id, diff_summary, seconds, failed, update):
    """保存后的终态：只有无失败、无差异才记为「草稿已保存」（批量扫描据此跳过）；
    否则记为「阻塞」并保留草稿ID供人工核对；已有草稿ID一律阻塞、不自动重放。
    failed: [{'field': 字段名, 'error': 原因}]；diff_summary: 比对结论，「无差异」或空串视为干净。"""
    problems = [f"{f.get('field')}：{f.get('error', '')}".rstrip('：') for f in failed or []]
    if diff_summary not in ('无差异', '', None):
        problems.append(f'差异：{diff_summary}')
    if not problems:
        return finish_saved(product_rid, draft_id, diff_summary, seconds, update)
    update(product_rid, {'草稿状态': '阻塞', '草稿ID': draft_id, '字段差异摘要': diff_summary, '耗时秒': seconds,
                         '阻塞原因': '；'.join(problems)[:500]})


def mark_blocked(product_rid, reason, update):
    update(product_rid, {'草稿状态': '阻塞', '阻塞原因': reason, '字段差异摘要': ''})


def mark_unknown(product_rid, update):
    update(product_rid, {'草稿状态': '未知'})
