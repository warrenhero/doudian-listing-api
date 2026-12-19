#!/usr/bin/env python3
"""Offline draft-only planning/verification. No browser, Lark, approval or publishing."""
import argparse, copy, hashlib, json, re, sys
sys.path.insert(0, str(__import__('pathlib').Path(__file__).resolve().parent))
import size_media_rules as layout
from decimal import Decimal, InvalidOperation
from pathlib import Path
from urllib.parse import parse_qs, urlparse

class GuardError(ValueError):
    pass

def digest(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()).hexdigest()

def present(value):
    return value is not None and value != '' and value != []

def number(value, integer=False, minimum=None):
    if isinstance(value, bool): raise GuardError('布尔值不是数量')
    try: n = Decimal(str(value))
    except (InvalidOperation, ValueError): raise GuardError('非法数值')
    if not n.is_finite(): raise GuardError('非有限数值')
    if integer and n != n.to_integral_value(): raise GuardError('数量必须整数')
    if minimum is not None and n < Decimal(str(minimum)): raise GuardError('数值低于下限')
    return str(n)

def evidence(fact):
    return isinstance(fact, dict) and present(fact.get('source_ref')) and fact.get('origin') in ('customer', 'customer_confirmed', 'approved_warehouse') and fact.get('nature') == 'real' and fact.get('confirmed') is not False

def rule_content(rule):
    return {k:v for k,v in rule.items() if k not in ('approved_hash', 'business_confirmed', 'technical_verified', 'status', 'reviewer')}

def allowed_rule(rule, packet, field):
    return (isinstance(rule, dict) and rule.get('status') == 'approved'
        and rule.get('business_confirmed') is True and rule.get('technical_verified') is True
        and present(rule.get('reviewer')) and rule.get('shop') == packet['shop']
        and rule.get('category') == packet['category'] and rule.get('field') == field['key']
        and present(field.get('context_hash')) and present(rule.get('context_hash'))
        and rule.get('context_hash') == field.get('context_hash')
        and rule.get('approved_hash') == digest(rule_content(rule)))

def plan(packet):
    if packet.get('mode') != 'draft_only' or packet.get('publish') is not False: raise GuardError('仅允许draft_only且publish=false')
    if packet.get('save_authorized') is not True: raise GuardError('缺本次草稿保存范围')
    if packet.get('execution_paused') is True:raise GuardError('本次仍暂停，仅允许读取/规则审阅；须当前用户明确恢复后写入')
    for key in ('shop','style_key','category','source_hash'):
        if not isinstance(packet.get(key),str) or not packet[key].strip(): raise GuardError('目标或来源缺失: '+key)
    page=packet.get('page',{})
    if page.get('shop') != packet['shop'] or page.get('category') != packet['category']: raise GuardError('实际店铺/叶子类目与来源不符')
    if page.get('eligibility') != 'confirmed' or page.get('blocked') is not False: raise GuardError('经营资格/页面阻塞未核')
    if page.get('new_or_authorized_draft') is not True: raise GuardError('不得写正式商品或不明确的目标')
    if packet.get('source_conflicts'): raise GuardError('原始事实存在冲突')
    fields=page.get('fields')
    if not isinstance(fields,list): raise GuardError('未提供字段观察')
    keys=[x['key'] for x in fields]
    if len(set(keys))!=len(keys): raise GuardError('重复字段身份')
    facts=packet.get('facts',{})
    allowed=[]; gaps=[]; custom_actions=[]; hard_blocks=[]
    def gap(key,reason,required=False): gaps.append({'field':key,'reason':reason,'required_for_publish':required,'status':'unresolved'})
    for f in fields:
        key=f['key'];fact=facts.get(key);required=f.get('required') is True
        if not evidence(fact) or not present(fact.get('value')):
            gap(key,'缺真实来源/证据或值',required);continue
        if f.get('unsupported') is True:
            gap(key,'当前控件未适配',required);continue
        value=copy.deepcopy(fact['value']);typ=f.get('type')
        if f.get('erp_linkage') is True and fact.get('linkage_confirmed') is not True:
            gap(key,'ERP联动未确认',required);continue
        if f.get('claim_sensitive') is True and fact.get('claim_approved') is not True:
            gap(key,'声明或报告适用证据未审核',required);continue
        if typ in ('enum','multi_enum'):
            options=f.get('options',[])
            if f.get('options_complete') is not True:
                gap(key,'选项观察不完整',required);continue
            vals=value if typ=='multi_enum' else [value]
            if not isinstance(vals,list) or not vals or any(not isinstance(v,str) for v in vals): raise GuardError('枚举原值形态错误: '+key)
            if len(vals)!=len(set(vals)):raise GuardError('重复枚举: '+key)
            r=fact.get('mapping');targets=vals
            if r is not None:
                if not allowed_rule(r,packet,f):gap(key,'映射未审核/指纹或范围不符',required);continue
                try: targets=[r['mapping'][v] for v in vals]
                except KeyError:gap(key,'批准映射未覆盖原值',required);continue
            selected=[]
            for v in targets:
                exact=[o for o in options if o.get('label')==v and present(o.get('id')) and o.get('disabled') is not True]
                if len(exact)!=1:break
                selected.append({'label':v,'id':exact[0]['id']})
            if len(selected)!=len(vals):
                missing=[v for v in targets if not any(o.get('label')==v and present(o.get('id')) and o.get('disabled') is not True for o in options)]
                ambiguous=[v for v in targets if sum(o.get('label')==v and present(o.get('id')) and o.get('disabled') is not True for o in options)>1]
                c=packet.get('custom_option_authorization',{})
                permitted=(f.get('allow_custom') is True and present(f.get('custom_entry_source_ref')) and c.get('enabled') is True and c.get('shop')==packet['shop'] and present(c.get('source_ref')) and f.get('custom_identity_or_qualification') is not True)
                if missing and not ambiguous and permitted:
                    custom_actions.append({'field':key,'label':f.get('label',key),'values':missing,'source_ref':fact['source_ref'],'authorization_ref':c['source_ref'],'state':'requires_create_then_reobserve'})
                    gap(key,'待正常新建原描述、回读ID后重新冻结',required)
                else:gap(key,'枚举无唯一精确选项，主动询问；不取首条',required)
                continue
            value=selected if typ=='multi_enum' else selected[0]
        elif typ in ('number','integer','range'):
            if not present(f.get('unit')) or fact.get('unit') != f['unit']:raise GuardError('数值单位未明确或不符: '+key)
            if typ=='range':
                if not isinstance(value,list) or len(value)!=2: raise GuardError('区间须保留上下界')
                value=[number(v, minimum=f.get('minimum')) for v in value]
                if Decimal(value[0])>Decimal(value[1]):raise GuardError('区间上下界倒置')
            else:value=number(value,integer=typ=='integer',minimum=f.get('minimum'))
        elif typ=='material':
            if not isinstance(value,dict) or not value:raise GuardError('成分须逐部件结构化')
            for part,parts in value.items():
                if not isinstance(parts,list) or not parts:raise GuardError('成分部件为空')
                names=[x['name'] for x in parts]
                if any(not isinstance(n,str) or not n.strip() for n in names):raise GuardError('材质名称须真实非空原文')
                if len(set(names))!=len(names):raise GuardError('重复成分')
                total=sum(Decimal(number(x['percent'],minimum=0)) for x in parts)
                if total!=Decimal('100'):raise GuardError('成分合计不为100%: '+part)
            # No material-name whitelist: authentic source abbreviations are kept verbatim.
            # Custom creation is an action proposal, never implicit platform verification.
            if f.get('material_options_verified') is not True:
                c=packet.get('material_source_name_authorization',{})
                obs=f.get('material_options',{});miss=[];bad=[]
                if f.get('material_options_complete') is True:
                    for part,parts in value.items():
                        for item in parts:
                            exact=[o for o in obs.get(part,[]) if o.get('label')==item['name'] and present(o.get('id')) and o.get('disabled') is not True]
                            if not exact:miss.append({'part':part,'name':item['name'],'percent':item['percent']})
                            elif len(exact)!=1:bad.append(item['name'])
                permitted=(c.get('enabled') is True and c.get('shop')==packet['shop'] and present(c.get('source_ref')) and f.get('allow_material_custom') is True and present(f.get('material_custom_entry_source_ref')) and f.get('custom_identity_or_qualification') is not True)
                if miss and not bad and permitted and f.get('material_options_complete') is True:
                    custom_actions.append({'field':key,'kind':'material_source_name','values':miss,'source_ref':fact['source_ref'],'authorization_ref':c['source_ref'],'state':'requires_create_then_reobserve'})
                    gap(key,'按源材质原名/缩写正常新建，回读真实ID后重新冻结',required)
                else:gap(key,'材质当前选项/入口未核或身份歧义；无入口不能猜别名代填',required)
                continue
        elif typ=='text':
            if not isinstance(value,str):raise GuardError('文本原值类型不符: '+key)
        elif typ=='attachment':
            if not isinstance(value,list) or not value or any(not isinstance(x,dict) or not present(x.get('hash')) or not present(x.get('source_ref')) for x in value):raise GuardError('附件来源缺失')
        else:gap(key,'新控件类型未适配',required);continue
        allowed.append({'field':key,'label':f.get('label',key),'type':typ,'value':value,'source_ref':fact['source_ref'],'raw_value':fact['value'],'unit':fact.get('unit')})
    for key in facts.keys()-set(keys):gap(key,'源字段尚未找到对应平台字段')
    skus=packet.get('skus',[])
    if not isinstance(skus,list):raise GuardError('SKU必须为实际组合列表')
    combos=[];safe_skus=[]
    for row in skus:
        if not isinstance(row.get('spec_source_ref'),str) or not row['spec_source_ref'] or row.get('spec_options_verified') is not True:raise GuardError('SKU组合来源或现场选项未核')
        if not isinstance(row.get('spec'),dict) or not row['spec'] or any(not isinstance(v,str) or not v for v in row['spec'].values()):raise GuardError('SKU规格键缺失')
        combo=digest(row['spec'])
        if combo in combos:raise GuardError('重复SKU组合')
        combos.append(combo);s={'spec':copy.deepcopy(row['spec'])}
        for key in ('price','stock','merchant_code'):
            f=row.get(key)
            if not evidence(f) or not present(f.get('value')):gap('SKU:'+combo+':'+key,'缺真实来源或值');continue
            if key=='merchant_code' and f.get('linkage_confirmed') is not True:gap('SKU:'+combo+':'+key,'ERP联动未核');continue
            if key=='merchant_code':s[key]=copy.deepcopy(f)
            else:
                if f.get('unit')!=('CNY' if key=='price' else '件'):raise GuardError('SKU价格或库存单位未核')
                s[key]={'value':number(f['value'],integer=key=='stock',minimum=0),'source_ref':f['source_ref']}
        s['spec_source_ref']=row['spec_source_ref']
        for key in ('size_remark','weight_range','height_range'):
            f=row.get(key)
            if f is None:continue
            if not evidence(f) or not present(f.get('value')):gap('SKU:'+combo+':'+key,'缺真实来源或值，主动询问');continue
            if key=='size_remark':
                if not isinstance(f['value'],str):raise GuardError('尺码备注必须保留文本')
                s[key]=copy.deepcopy(f)
            else:
                if f.get('unit')!=('斤' if key=='weight_range' else 'cm'):raise GuardError('推荐区间单位未核')
                values=f['value']
                if not isinstance(values,list) or len(values)!=2:raise GuardError('推荐区间须两个端点')
                numbers=[number(x,minimum=0) for x in values]
                if Decimal(numbers[0])>=Decimal(numbers[1]):raise GuardError('推荐区间不递增')
                s[key]={'value':numbers,'source_ref':f['source_ref'],'unit':f['unit']}
        pic=row.get('spec_image')
        if pic is not None:
            image_match=(evidence(pic) and isinstance(pic.get('value'),dict) and present(pic['value'].get('hash')) and pic.get('style_key')==packet['style_key'] and pic.get('color')==(row['spec'].get('颜色') or row['spec'].get('颜色分类')))
            if not image_match:
                gap('SKU:'+combo+':spec_image','规格图款式/颜色/来源未配对，主动询问')
            else:s['spec_image']=copy.deepcopy(pic)
        if row.get('spec_image_required') is True or page.get('color_spec_image_required') is True:
            if 'spec_image' not in s or s['spec_image']['value'].get('aspect_ratio')!='1:1':
                hard_blocks.append({'field':'SKU:'+combo+':spec_image','reason':'本次颜色规格图为必需，缺有来源1:1图片，须制作/上传核验；失败不可降级可选优化'})
        safe_skus.append(s)
    size_plan=None;media_plan=None
    try:
        if 'full_style_skus' in packet or page.get('size_assistant_required') is True:
            size_plan=layout.sizes(packet)
            gaps.extend(size_plan['gaps'])
            if not size_plan['ready'] and page.get('size_assistant_required') is True:
                hard_blocks.append({'field':'尺码助手','reason':'本次售卖尺码集合/来源未明确，不能从其他款或额外SKU补造'})
        if 'media_assets' in packet:
            media_plan=layout.media(packet);gaps.extend(media_plan['gaps'])
    except layout.LayoutError as exc:raise GuardError(str(exc)) from exc
    if not allowed and not safe_skus and not custom_actions:raise GuardError('没有任何可填写来源，不生成空草稿')
    identity=digest({'shop':packet['shop'],'style_key':packet['style_key']})
    out={'version':'0.2','mode':'draft_only','publish':False,'shop':packet['shop'],'style_key':packet['style_key'],'category':packet['category'],'identity_key':identity,'input_hash':digest(packet),'source_hash':packet['source_hash'],'allowed_fields':allowed,'skus':safe_skus,'gaps':gaps,'field_discovery_complete':page.get('fields_complete') is True,'production_ready':False,'save_attempt_allowed':True}
    if size_plan is not None:out['size_assistant']=size_plan
    if media_plan is not None:out['detail_media']=media_plan
    out['custom_actions']=custom_actions
    for f in fields:
        if f.get('brand_exact_required') is True and not any(x['field']==f['key'] for x in allowed):
            hard_blocks.append({'field':f['key'],'reason':'品牌必须完全同名且正常候选唯一，不得留无品牌/选相似项/提交申请后继续'})
    out['hard_blocks']=hard_blocks
    out['save_attempt_allowed']=not bool(custom_actions or hard_blocks)
    out['questions']=[dict(x,ask_scope=True,question='请确认本款填法，并说明仅本款或适用类目/店铺通用规则与例外') for x in gaps if not any(a['field']==x['field'] for a in custom_actions)]
    coverage=packet.get('coverage',[])
    if not isinstance(coverage,list):raise GuardError('coverage必须列表')
    required_coverage=[x for x in coverage if x.get('has_source') is True or x.get('business_required') is True]
    if any(not isinstance(x.get('key'),str) or not x['key'] for x in required_coverage):raise GuardError('coverage缺稳定字段键')
    if len({x['key'] for x in required_coverage})!=len(required_coverage):raise GuardError('coverage重复字段键')
    if size_plan is not None and size_plan['ready'] and not any(x.get('key')=='size_assistant' for x in required_coverage):
        required_coverage.append({'key':'size_assistant','has_source':True,'business_required':True,'must_fill':page.get('size_assistant_required') is True,'source_ref':size_plan['source_ref']})
    if media_plan is not None and media_plan['ordered'] and not any(x.get('key')=='detail_media' for x in required_coverage):
        required_coverage.append({'key':'detail_media','has_source':True,'business_required':True,'must_fill':True,'source_ref':'media_assets:current-frozen-manifest'})
    out['required_coverage']=required_coverage
    out['plan_hash']=digest(out)
    return out

def resume(identity_key, input_hash, journal, matches, lookup_complete):
    if lookup_complete is not True:return 'hold_lookup_incomplete'
    if len(matches)>1:return 'hold_ambiguous'
    if journal:
        if journal.get('identity_key')!=identity_key:raise GuardError('流水属于其他商品')
        if journal.get('state') in ('running','saving','unknown','saved_pending_verify'):return 'recover_read_only'
        if journal.get('state') in ('saved','saved_with_diff'):
            if journal.get('input_hash')!=input_hash:return 'hold_input_changed'
            if len(matches)==1 and matches[0].get('id')==journal.get('draft_id'):return 'reuse_verified_draft'
            return 'hold_prior_draft_missing'
        return 'hold_unknown_journal_state'
    if matches:return 'hold_existing_candidate'
    return 'new_allowed'

def verify(expected, actual):
    if not isinstance(expected.get('checks'),dict) or not expected['checks']:raise GuardError('缺少保存前检查集合')
    if not isinstance(actual.get('published'),bool) or actual['published'] is not False:raise GuardError('发布状态不明确/不在草稿范围')
    list_e=actual.get('list',{});edit=actual.get('edit',{})
    if list_e.get('complete') is not True:raise GuardError('草稿列表未加载或读取不完整')
    matches=list_e.get('matches',[])
    if len(matches)!=1:raise GuardError('草稿实体不唯一')
    row=matches[0];did=row.get('id')
    if not did or row.get('shop')!=expected['shop'] or row.get('status')!='待提交':raise GuardError('列表身份或状态不符')
    # 标题仅辅助，款式与实际页身份必须独立核。
    if edit.get('id')!=did or edit.get('shop')!=expected['shop'] or edit.get('style_key')!=expected['style_key'] or edit.get('category')!=expected['category']:raise GuardError('重新打开的草稿身份不符')
    u=urlparse(edit.get('url',''));query=parse_qs(u.query)
    if u.scheme!='https' or u.hostname!='fxg.jinritemai.com' or query.get('product_id')!=[did] or query.get('entrance')!=['draft']:raise GuardError('非真实草稿编辑入口')
    diffs=[];checks=[];unordered=set(expected.get('unordered') or [])
    for label,want in expected.get('checks',{}).items():
        observed=actual.get('observed',{})
        found=label in observed
        got=observed.get(label);same=got==want
        # 多选字段的展示顺序由平台按选择先后排列，集合一致即通过；顺序敏感项（SKU顺序/尺码表顺序等）不入 unordered。
        if not same and label in unordered and isinstance(want,list) and isinstance(got,list) and all(not isinstance(x,(list,dict)) for x in want+got):
            same=sorted(got)==sorted(want)
        check={'field':label,'observed':found,'match':found and same}
        checks.append(check)
        if not check['match']:diffs.append(label)
    coverage_gaps=[]
    required=expected.get('required_coverage',[])
    results=actual.get('coverage',{})
    if required and not isinstance(results,dict):raise GuardError('实际coverage须按字段键映射')
    valid={'filled_verified','pending_customer','blocked_control','source_missing','customer_skip'}
    for item in required:
        key=item['key'];r=results.get(key)
        if not isinstance(r,dict) or r.get('status') not in valid or not present(r.get('evidence_ref')):
            coverage_gaps.append({'key':key,'reason':'未对有源字段/必需业务项记录实际结果'});continue
        if r['status']=='filled_verified' and (key not in expected['checks'] or key not in actual.get('observed',{}) or actual['observed'][key]!=expected['checks'][key]):
            coverage_gaps.append({'key':key,'reason':'填写状态未有独立值核对'})
        if item.get('must_fill') is True and r['status']!='filled_verified':coverage_gaps.append({'key':key,'reason':'本次明确必填项未完成，不可当可跳过缺口'})
        if r['status']!='filled_verified' and not present(r.get('reason')):coverage_gaps.append({'key':key,'reason':'未填原因缺失'})
        if r['status']=='pending_customer' and (r.get('asked') is not True or not present(r.get('question_ref'))):coverage_gaps.append({'key':key,'reason':'待确认但未主动提问'})
        if r['status']=='customer_skip' and not present(r.get('decision_ref')):coverage_gaps.append({'key':key,'reason':'客户跳过缺明确决定'})
        if r['status']=='source_missing' and item.get('has_source') is True:coverage_gaps.append({'key':key,'reason':'已有来源不能标缺资料'})
    coverage_complete=bool(required) and not coverage_gaps
    return {'entity_verified':True,'content_passed':not diffs,'checks':checks,'differences':diffs,'coverage_complete':coverage_complete,'coverage_gaps':coverage_gaps,'business_complete':coverage_complete and not diffs and all(results.get(x['key'],{}).get('status') in ('filled_verified','customer_skip') for x in required),'draft_id':did,'draft_url':edit['url'],'published':False,'platform_defaults':actual.get('platform_defaults',[]),'production_ready':False}

def main():
    a=argparse.ArgumentParser();a.add_argument('action',choices=['plan','verify','resume']);a.add_argument('--input',required=True);a.add_argument('--output',required=True);p=a.parse_args()
    data=json.loads(Path(p.input).read_text(encoding='utf-8'))
    out=plan(data) if p.action=='plan' else verify(**data) if p.action=='verify' else {'decision':resume(**data)}
    target=Path(p.output)
    with target.open('x',encoding='utf-8') as f:json.dump(out,f,ensure_ascii=False,indent=2)
    print(json.dumps({'action':p.action,'output':str(target),'production_ready':False},ensure_ascii=False))
if __name__=='__main__':main()
