"""通用控件引擎（离线计划器）：校验现场观察，产出 Playwright MCP 动作序列。

浏览器由豆包调用 playwright-browser-automation 技能执行；本模块不启动浏览器、
不访问私有接口、不提供发布/保存动作。每步执行后由执行方重新 browser_snapshot 回读。
"""

from decimal import Decimal,InvalidOperation

class ControlError(ValueError): pass
TYPES={'text','number','enum','multi_enum','material','range','attachment','sku_table'}
STEP_TOOLS={'browser_tabs','browser_snapshot','browser_click','browser_type','browser_file_upload'}
BLOCKED_LABELS=('发布商品','保存草稿','删除','批量发布')

def _dec(value):
 if value is None or isinstance(value,bool):raise ControlError('非法数值')
 try:n=Decimal(str(value))
 except (InvalidOperation,ValueError):raise ControlError('非法数值')
 if not n.is_finite():raise ControlError('非有限数值')
 return n


def step(tool,args,**meta):
 if tool not in STEP_TOOLS:raise ControlError('未知动作工具')
 out={'tool':tool,'args':args}
 out.update({k:v for k,v in meta.items() if v is not None})
 return out


class Engine:
 def __init__(self,write=False):self.write=write

 def attach(self,target,tabs,page):
  hits=[t for t in tabs if t.get('url')==target['url']]
  if len(hits)!=1:raise ControlError('当前目标标签不唯一')
  if page.get('url')!=target['url']:raise ControlError('目标页面漂移')
  if target.get('shop') and target['shop'] not in (page.get('text') or ''):raise ControlError('当前店名未核')
  if self.write and target.get('new_or_authorized_draft') is not True:raise ControlError('缺草稿写入范围')
  return self._plan('attach',[step('browser_tabs',{'action':'select','index':hits[0]['index']}),
                               step('browser_snapshot',{})])

 def discover(self,rows):
  """把当前快照提取的字段行整理成字段描述；ref/容器仅属于当前页面，不当永久身份。"""
  out=[]
  for row in rows:
   label=row.get('label')
   classes=' '.join(x or '' for x in row.get('class',[]))
   if not label and '面料材质' in (row.get('text') or ''):label='面料材质'
   if not label:continue
   typ='material' if 'composition' in classes else 'multi_enum' if 'multiple' in classes or 'tree-select' in classes else 'enum' if 'select' in classes else 'number' if 'number' in row.get('types',[]) else 'text'
   out.append({'label':label,'type':typ,'text':row.get('text'),'selected':row.get('selected',[]),'ref':row['ref'],'locator_scope':'current_snapshot_only'})
  return out

 def open_enum(self,field):
  self._write_guard(field)
  return self._plan(field['label'],[step('browser_click',{'element':field['label'],'ref':field['ref']})],
                    note='菜单打开后重新 browser_snapshot，只读当前字段菜单，完整后再 choose')

 def choose(self,field,wants,options,complete):
  self._write_guard(field)
  if complete is not True:raise ControlError('菜单观察不完整，先采集，不选首条')
  wants=wants if isinstance(wants,list) else [wants];chosen=[]
  for want in wants:
   hits=[o for o in options if (o.get('title') or o.get('text'))==want and o.get('disabled') is not True]
   if len(hits)!=1:raise ControlError('选项未唯一精确匹配')
   if not (hits[0].get('id') or hits[0].get('data-value')):raise ControlError('选项稳定身份未核，不把ref当平台ID')
   if hits[0].get('visible') is False:raise ControlError('选项不在当前可操作层')
   chosen.append(hits[0])
  steps=[step('browser_click',{'element':w,'ref':o['ref']}) for o,w in zip(chosen,wants) if o.get('aria-selected')!='true']
  return self._plan(field['label'],steps,labels=wants,readback=True)

 def fill(self,field,value,source_ref,unit=None,inputs=None):
  """inputs 为执行方从当前快照读到的输入框 [{ref,value,disabled}]。"""
  self._write_guard(field)
  if not source_ref:raise ControlError('无真实值来源')
  if field.get('unit') and field['unit']!=unit:raise ControlError('单位不符')
  if field['type'] not in ('text','number','range'):raise ControlError('此控件使用对应专用处理器')
  vals=value if field['type']=='range' else [value]
  if field['type']=='range':
   if not isinstance(vals,list) or len(vals)!=2:raise ControlError('区间必须递增两端点')
   if _dec(vals[0])>=_dec(vals[1]):raise ControlError('区间必须递增两端点')
  inputs=list(inputs or [])
  if len(inputs)!=len(vals):raise ControlError('输入框配对不唯一')
  steps=[]
  for a,v in zip(inputs,vals):
   if a.get('disabled'):raise ControlError('disabled不可强制写')
   if str(a.get('value',''))!=str(v):steps.append(step('browser_type',{'element':field['label'],'ref':a['ref'],'text':str(v)}))
  return self._plan(field['label'],steps,value=value,readback=True)

 def material_percent(self,rows,parts,source_ref):
  if not self.write or not source_ref:raise ControlError('材质写入未授权/无来源')
  if not isinstance(parts,list):raise ControlError('成分须为列表')
  total=Decimal(0)
  for p in parts:
   n=_dec(p.get('percent') if isinstance(p,dict) else None)
   if n<0 or n>100:raise ControlError('成分比例须在0-100之间')
   total+=n
  if total!=Decimal(100):raise ControlError('成分总和须100%')
  actions=[]
  for p in parts:
   hits=[r for r in rows if r['name']==p['name']]
   if len(hits)!=1 or len(hits[0]['inputs'])!=1:raise ControlError('材质已选行/输入不唯一，先正常搜索选择材质')
   actions.append((hits[0]['inputs'][0],p['percent']))
  steps=[step('browser_type',{'element':r.get('name'),'ref':r['ref'],'text':str(v)}) for r,v in actions]
  return self._plan('面料材质',steps,readback=True)

 def upload(self,field,path,source_ref,current_assets,expected_key,file_inputs):
  self._write_guard(field)
  if not source_ref or not expected_key:raise ControlError('图片来源/身份缺失')
  if expected_key in (current_assets or []):return self._plan(field['label'],[],status='already_present')
  file_inputs=list(file_inputs or [])
  if len(file_inputs)!=1:raise ControlError('当前上传框未唯一/异步重建中')
  return self._plan(field['label'],[step('browser_file_upload',{'paths':[path],'ref':file_inputs[0]['ref']})],do_not_repeat=True)

 def _plan(self,field,steps,status='pending_execution',**meta):
  out={'status':status,'field':field,'steps':steps}
  out.update({k:v for k,v in meta.items() if v is not None})
  if steps:out['next']='执行 steps 后用 browser_snapshot 回读，与 value/labels 对照'
  return out

 def _write_guard(self,field):
  if not self.write:raise ControlError('只读模式禁止填写')
  if field.get('type') not in TYPES or not field.get('ref'):raise ControlError('未适配类型/当前容器缺失')
  if field.get('label') in BLOCKED_LABELS:raise ControlError('状态操作不属于控件引擎')
