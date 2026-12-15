"""Split explicitly confirmed numbered material parts; never rename materials or write UI."""
import copy,re
from decimal import Decimal,InvalidOperation

class MaterialError(ValueError):pass
MARKER=re.compile(r'(?<![\d.])(\d+)\s*[:：]')

def split_parts(raw,part_mapping,source_ref,confirmation_ref):
    if not isinstance(raw,str) or not raw.strip():raise MaterialError('材质原文为空/不是文本')
    if not source_ref or not confirmation_ref:raise MaterialError('原文或编号部件确认来源缺失')
    if not isinstance(part_mapping,dict) or part_mapping!={'1':'主面料','2':'里料'}:
        raise MaterialError('当前仅支持已明确的1主面料/2里料，其他编号需新确认')
    markers=list(MARKER.finditer(raw))
    if not markers:raise MaterialError('没有明确编号，不自动套1/2分段规则')
    if raw[:markers[0].start()].strip():raise MaterialError('编号前有未归属文字，先核来源')
    seen=set();parts=[]
    for i,m in enumerate(markers):
        number=m.group(1)
        if number not in part_mapping:raise MaterialError('未知部件编号:'+number)
        if number in seen:raise MaterialError('重复部件编号:'+number)
        seen.add(number)
        start=m.end();end=markers[i+1].start() if i+1<len(markers) else len(raw)
        text=raw[start:end]
        # Separator belongs to structure; exact original source span is retained separately.
        value=text.strip().rstrip(';；').rstrip()
        if not value:raise MaterialError('编号部件内容为空:'+number)
        parts.append({'number':number,'part':part_mapping[number],'raw_value':value,
                      'raw_span':text,'span':[start,end],'source_ref':source_ref,
                      'confirmation_ref':confirmation_ref})
    if seen!=set(part_mapping):raise MaterialError('1/2部件不完整，不补造缺失部件')
    return {'raw':raw,'parts':parts,'part_mapping':copy.deepcopy(part_mapping),
            'source_ref':source_ref,'confirmation_ref':confirmation_ref,
            'part_meaning_confirmed':True,'material_identity_confirmed':False,
            'platform_write_allowed':False,
            'notes':['编号归属与源原名填写是独立规则；不确认UP/PU化学含义，不自动改别名。',
                     '主面料和里料各自完整解析并核100%合计；不跨部件凑总数。',
                     '不修改客户原字段；平台下拉及适用范围另核。']}

PERCENT=re.compile(r'(?<![\d.])(?:\d+(?:\.\d+)?)\s*[%％]')
def parse_composition(raw,source_ref,source_name_policy):
    if not isinstance(raw,str) or not raw.strip() or not source_ref:raise MaterialError('成分原文/来源缺失')
    if not isinstance(source_name_policy,dict) or source_name_policy.get('confirmed') is not True or not source_name_policy.get('source_ref'):
        raise MaterialError('缺客户原名/缩写照填策略确认')
    marks=list(PERCENT.finditer(raw))
    if not marks or raw[:marks[0].start()].strip():raise MaterialError('成分须百分比在名称前且无未归属前缀，其他结构先核')
    parts=[];seen=set()
    for i,m in enumerate(marks):
        end=marks[i+1].start() if i+1<len(marks) else len(raw)
        original=raw[m.end():end];name=original.strip().strip(';；,，、').strip()
        if not name or '%' in name or '％' in name or ':' in name or '：' in name:raise MaterialError('成分名称为空或含未解析结构')
        if name in seen:raise MaterialError('同部件重复材质名称，不静默合并')
        seen.add(name)
        try:n=Decimal(m.group(0).replace('％','%').replace('%','').strip())
        except InvalidOperation:raise MaterialError('百分比无效')
        if not 0<n<=100:raise MaterialError('百分比须大于0且不超过100')
        parts.append({'name':name,'percent':int(n) if n==n.to_integral_value() else float(n),'raw_name_span':original,'span':[m.start(),end],'source_ref':source_ref})
    if sum(Decimal(str(x['percent'])) for x in parts)!=100:raise MaterialError('本部件比例须合计100，不猜剩余')
    return {'raw':raw,'parts':parts,'source_ref':source_ref,'policy_ref':source_name_policy['source_ref'],
            'source_names_authorized':True,'chemical_identity_inferred':False,'platform_options_verified':False,'platform_write_allowed':False}
