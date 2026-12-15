"""Write draft state back to the customer Base products table. update(product_rid, fields) is injected by the caller."""


class AlreadyFilled(RuntimeError):
    pass


def _one(v):
    return v[0] if isinstance(v, list) and v else v


def begin_fill(product, update):
    state = _one(product.get('草稿状态'))
    if state == '阻塞' and product.get('草稿ID'):  # 上轮已存草稿但有未闭合项：在同一草稿上继续
        return begin_update(product, update)
    if state == '未知':
        raise AlreadyFilled('草稿状态为未知：先只读恢复，不重放')
    if product.get('草稿ID') or state in ('填充中', '草稿已保存'):
        raise AlreadyFilled(f'已有草稿或正在填充（状态={state}，草稿ID={product.get("草稿ID")}），禁止重复填充')
    update(product['record_id'], {'草稿状态': '填充中'})


def begin_update(product, update):
    """用户明确选择重跑时使用：允许已有草稿ID，进入填充态更新同一份草稿。"""
    state = _one(product.get('草稿状态'))
    if state == '未知':
        raise AlreadyFilled('草稿状态为未知：先只读恢复，不重放')
    if state == '填充中':
        raise AlreadyFilled('草稿正在填充，禁止重复进入')
    update(product['record_id'], {'草稿状态': '填充中'})


def finish_saved(product_rid, draft_id, diff_summary, seconds, update):
    update(product_rid, {'草稿状态': '草稿已保存', '草稿ID': draft_id, '字段差异摘要': diff_summary, '耗时秒': seconds})


def finish_result(product_rid, draft_id, diff_summary, seconds, failed, update):
    """保存后的终态：只有无失败、无差异才记为「草稿已保存」（批量扫描据此跳过）；
    否则记为「阻塞」并保留草稿ID，批量重扫时会再次处理，且 begin_fill 允许在同一草稿上继续。
    failed: [{'field': 字段名, 'error': 原因}]；diff_summary: 比对结论，「无差异」或空串视为干净。"""
    problems = [f"{f.get('field')}：{f.get('error', '')}".rstrip('：') for f in failed or []]
    if diff_summary not in ('无差异', '', None):
        problems.append(f'差异：{diff_summary}')
    if not problems:
        return finish_saved(product_rid, draft_id, diff_summary, seconds, update)
    update(product_rid, {'草稿状态': '阻塞', '草稿ID': draft_id, '字段差异摘要': diff_summary, '耗时秒': seconds,
                         '阻塞原因': '；'.join(problems)[:500]})


def mark_blocked(product_rid, reason, update):
    update(product_rid, {'草稿状态': '阻塞', '阻塞原因': reason})


def mark_unknown(product_rid, update):
    update(product_rid, {'草稿状态': '未知'})
