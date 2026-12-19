"""Declarative, offline Base rules. Never eval code or infer missing facts."""
import copy,hashlib,json
class RuleError(ValueError):pass
OPS={'source','default','map','template','media_order','size_scope','material_parts'}
SCOPES={'global':0,'shop':1,'category':2,'product':3,'sku':4}
def digest(x):return hashlib.sha256(json.dumps(x,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()).hexdigest()
def validate(r):
 if not isinstance(r,dict):raise RuleError('规则必须为对象')
 if r.get('op') not in OPS:raise RuleError('未知规则操作，禁止执行自由代码/指令')
 if r.get('scope') not in SCOPES or not r.get('key') or not r.get('source_ref'):raise RuleError('规则身份/范围/证据缺失')
 if r['scope']!='global' and not r.get('scope_value'):raise RuleError('范围未绑定')
 conditions=r.get('conditions',[])
 if not isinstance(conditions,list):raise RuleError('条件必须数组')
 for c in conditions:
  if not isinstance(c,dict) or c.get('op') not in ('eq','in','exists','missing') or not c.get('field'):raise RuleError('未知条件')
 if r['op']=='map' and not isinstance(r.get('mapping'),dict):raise RuleError('映射必须显式字典')
 if r['op']=='media_order':
  values=r.get('value')
  if not isinstance(values,list):raise RuleError('图片角色顺序非法')
  try:unique=len(set(values))==len(values)
  except TypeError:unique=False
  if not unique:raise RuleError('图片角色顺序非法')
 if r['op']=='size_scope' and r.get('value')!='sale_sku_sizes':raise RuleError('助手范围必须本次实际SKU尺码')
 if r['op']=='material_parts' and (r.get('part_mapping')!={'1':'主面料','2':'里料'} or not r.get('source_field')):raise RuleError('材质编号映射或来源字段未明确')
 if r['op']=='template':
  parts=r.get('parts',[])
  if not isinstance(parts,list) or any(not isinstance(p,dict) for p in parts):raise RuleError('模板分段必须对象数组')
 return r
def matches(r,ctx,facts):
 if r.get('shop') and ctx.get('shop')!=r['shop']:return False
 if r.get('category') and ctx.get('category')!=r['category']:return False
 if r.get('page_mode') and ctx.get('page_mode')!=r['page_mode']:return False
 key={'shop':'shop','category':'category','product':'style_key','sku':'sku_key'}.get(r['scope'])
 if key and ctx.get(key)!=r.get('scope_value'):return False
 unknown=False
 for c in r.get('conditions',[]):
  f=facts.get(c['field']);exists=isinstance(f,dict) and f.get('value') is not None
  if c['op']=='exists':ok=exists
  elif c['op']=='missing':ok=not exists
  elif not exists:unknown=True;continue
  elif c['op']=='eq':ok=f['value']==c.get('value')
  else:ok=f['value'] in c.get('value',[])
  if not ok:return False
 return None if unknown else True
def resolve(rules,ctx,facts):
 out=copy.deepcopy(facts);gaps=[];used=[];settings={};groups={};unknown={}
 rank=lambda r:(SCOPES[r['scope']],r.get('priority',0))
 for r in rules:
  validate(r)
  if r.get('state')!='active' or not r.get('business_confirmed') or not r.get('interpreter_verified'):continue
  if r.get('config_hash')!=digest({k:v for k,v in r.items() if k not in ('config_hash','state','business_confirmed','interpreter_verified')}):gaps.append({'key':r['key'],'kind':'rule_invalid','reason':'规则内容变更需重新确认'});continue
  m=matches(r,ctx,out)
  if m is None:
   gaps.append({'key':r['key'],'kind':'fact_missing','reason':'规则条件输入未知'})
   unknown.setdefault(r['key'],[]).append(r)
   continue
  if m:groups.setdefault(r['key'],[]).append(r)
 for key,rs in groups.items():
  if key in facts and facts[key].get('confirmed') is True:continue
  rs.sort(key=rank,reverse=True)
  top_rank=rank(rs[0]);top=[r for r in rs if rank(r)==top_rank]
  if any(rank(u)>=top_rank for u in unknown.get(key,[])):continue
  if len(top)!=1:gaps.append({'key':key,'kind':'rule_conflict','reason':'同级规则多条命中'});continue
  r=top[0];v=None;source=None
  if r['op']=='material_parts':
   from material_parts import split_parts,MaterialError
   src=out.get(r['source_field'],{})
   if src.get('nature')!='real' or src.get('origin') not in ('customer','customer_confirmed','approved_warehouse') or src.get('confirmed') is False:
    gaps.append({'key':key,'kind':'fact_unconfirmed','reason':'材质分段须真实且不被否认的客户原文'});continue
   try:settings[key]=split_parts(src.get('value'),r['part_mapping'],src.get('source_ref'),r['source_ref'])
   except MaterialError as exc:gaps.append({'key':key,'kind':'material_structure','reason':str(exc)});continue
   used.append(r['id']);continue
  if r['op'] in ('media_order','size_scope'):settings[key]=copy.deepcopy(r['value']);used.append(r['id']);continue
  if r['op']=='default':
   if key in out and out[key].get('value') is not None:continue
   v=copy.deepcopy(r.get('value'));source=r['source_ref']
  elif r['op'] in ('source','map'):
   src=out.get(r.get('source_field'),{});source=src.get('source_ref');v=src.get('value')
   if src.get('confirmed') is False or src.get('nature') in ('mock','candidate'):
    gaps.append({'key':key,'kind':'fact_unconfirmed','reason':'未确认/模拟来源不能提升为执行事实'});continue
   if r['op']=='map':
    if str(v) not in r['mapping']:gaps.append({'key':key,'kind':'rule_missing','reason':'原描述无映射'});continue
    v=r['mapping'][str(v)]
  elif r['op']=='template':
   parts=[]
   for p in r.get('parts',[]):
    if 'literal' in p:parts.append(p['literal'])
    elif p.get('field') in out and out[p['field']].get('value') is not None:parts.append(str(out[p['field']]['value']))
    else:parts=[];break
   if parts:v=''.join(parts);source=r['source_ref']
  if v is None or not source:gaps.append({'key':key,'kind':'fact_missing','reason':'取值缺事实或证据'});continue
  out[key]={'value':v,'source_ref':source,'rule_ref':r['id'],'confirmed':True,'origin':'customer_confirmed','nature':'real','unit':r.get('unit')};used.append(r['id'])
 return {'facts':out,'settings':settings,'used_rules':used,'gaps':gaps,'snapshot_hash':digest({'ctx':ctx,'facts':facts,'rules':rules}),'platform_write_verified':False}
def seal(r):
 r=copy.deepcopy(r);r['config_hash']=digest({k:v for k,v in r.items() if k not in ('config_hash','state','business_confirmed','interpreter_verified')});return r
