"""Official Lark CLI read/bind helpers and offline merge plans. No implicit writes."""
import json,subprocess,hashlib
from pathlib import Path
class BaseError(ValueError):pass
def read_rows(base,table,filter_json=None):
 result=[];offset=0
 while True:
  args=['lark-cli','base','+record-list','--base-token',base,'--table-id',table,'--as','user','--format','json','--limit','200','--offset',str(offset)]
  if filter_json is not None:args+=['--filter-json',json.dumps(filter_json,ensure_ascii=False)]
  p=subprocess.run(args,capture_output=True,text=True)
  if p.returncode:raise BaseError(p.stderr)
  d=json.loads(p.stdout)
  if d.get('ok') is not True:raise BaseError(d)
  v=d['data'];ids=v['record_id_list'];rows=v['data'];names=v['fields']
  if len(ids)!=len(rows) or len(v['field_id_list'])!=len(names):raise BaseError('Base矩阵身份/字段映射不完整')
  # Reverse links may have duplicate display names. Preserve by actual field ID, not overwrite.
  safe_names=[n if names.count(n)==1 else v['field_id_list'][i] for i,n in enumerate(names)]
  result += [dict(zip(safe_names,row),record_id=rid) for row,rid in zip(rows,ids)]
  if not v['has_more']:return result
  if not rows:raise BaseError('分页无推进')
  offset+=len(rows)
  if offset>1000:raise BaseError('范围超过1000，必须后端完整筛选后读取')
def normalize_rules(rows):
 out=[]
 for row in rows:
  if not row.get('引擎配置JSON'):continue
  r=json.loads(row['引擎配置JSON']);r.update(state='active' if row.get('状态')==['已生效'] else 'candidate',business_confirmed=row.get('业务已确认') is True,interpreter_verified=row.get('解释器已校验') is True,config_hash=row.get('配置指纹'))
  out.append(r)
 return out
def normalize_fields(rows):
 out=[]
 for row in rows:
  out.append({'key':row['字段键'],'label':row['平台字段名'],'type':row['控件类型'][0],'unit':row.get('单位'),'shop':row.get('适用店铺'),'category':row.get('叶子类目'),'page_mode':row.get('页面模式'),'id':row.get('字段身份'),'version':row.get('字典版本'),'complete':row.get('采集状态')==['完整已核'],'record_id':row['record_id'],'source_ref':row.get('证据URL')})
 return out
def load(binding,context):
 if binding.get('write_access_verified') is not True or not binding.get('base_token'):raise BaseError('客户Base未验证，不回退开发者Base')
 base=binding['base_token'];tables=binding['tables'];flt={'logic':'and','conditions':[['叶子类目','==',context['category']],['适用店铺','==',context['shop']]]}
 fields=read_rows(base,tables['field_dictionary'],flt)
 rule_filter={'logic':'or','conditions':[['范围级别','==',['通用']],['适用店铺','==',context['shop']]]}
 rules=read_rows(base,tables['rules'],rule_filter)
 keys={x['record_id'] for x in fields}
 opt_filter={'logic':'or','conditions':[['所属平台字段','intersects',[{'id':key}]] for key in keys]}
 options=read_rows(base,tables['option_dictionary'],opt_filter) if keys else []
 return {'fields':normalize_fields(fields),'options':options,'rules':normalize_rules(rules),'base_token':base,'source':'official_cli_current_user','platform_verified':False}
def merge_plan(incoming,current,key):
 """Keyed import proposals, preserving raw facts. Never silently overwrite confirmed rows."""
 index={};creates=[];updates={};conflicts=[]
 for row in current:
  value=row.get(key)
  if value in index:raise BaseError('现有业务键不唯一')
  index[value]=row
 seen=set()
 for row in incoming:
  value=row.get(key)
  if not value or value in seen:raise BaseError('导入业务键为空/重复')
  seen.add(value);old=index.get(value)
  if old is None:creates.append(row);continue
  changed={k:v for k,v in row.items() if old.get(k)!=v}
  if changed:conflicts.append({'key':value,'record_id':old['record_id'],'new_values':changed,'reason':'原值保留，必须确认冲突/版本后再写'})
 return {'create_records':creates,'update_records':updates,'conflicts':conflicts,'writes_performed':False}
