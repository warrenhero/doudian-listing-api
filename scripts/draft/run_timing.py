#!/usr/bin/env python3
"""Portable append-only stage/span timing. No browser, network or account writes."""
import argparse,contextlib,json,time,uuid
from pathlib import Path
from datetime import datetime,timezone

STAGES=['source','preflight','create','attributes','media','sku','size_assistant','fulfillment','pre_save','save','reopen_verify','base_writeback']
LABELS=['资料读取与冻结','店铺/草稿防重预检','创建页与类目','基础与类目属性','图片上传与编排','售卖SKU填写','全款尺码助手','服务履约','保存前核对','保存草稿','重开持久化回读','Base结果回写']
def now():return {'epoch':time.time(),'monotonic':time.monotonic(),'iso':datetime.now(timezone.utc).astimezone().isoformat(timespec='milliseconds')}
class Timer:
 def __init__(self,path):self.path=Path(path)
 def events(self):
  if not self.path.exists():return []
  return [json.loads(s) for s in self.path.read_text(encoding='utf-8').splitlines() if s.strip()]
 def emit(self,event,**data):
  row=dict(now(),event=event,**data)
  with self.path.open('a',encoding='utf-8') as f:f.write(json.dumps(row,ensure_ascii=False)+'\n')
  return row
 def start(self,**meta):
  if self.path.exists():raise ValueError('计时日志已存在，不能覆盖/重置')
  return self.emit('run_start',metadata=meta)
 def stage(self,name):
  if name not in STAGES:raise ValueError('未知计时阶段')
  return self.emit('stage',stage=name,label=LABELS[STAGES.index(name)])
 @contextlib.contextmanager
 def span(self,label,kind='browser_api',operations=0,retry=False):
  if kind not in ('browser_api','cli','offline','explicit_wait','user_wait'):raise ValueError('未知耗时类别')
  sid=uuid.uuid4().hex;self.emit('span_start',span=sid,label=label,kind=kind,operations=operations,retry=bool(retry))
  try:yield
  except BaseException as exc:self.emit('span_end',span=sid,status='error',error_type=type(exc).__name__);raise
  else:self.emit('span_end',span=sid,status='ok')
 def finish(self,status):return self.emit('run_end',status=status)
 def report(self):
  events=self.events();starts=[e for e in events if e['event']=='run_start']
  if len(starts)!=1:raise ValueError('缺唯一开始事件')
  phases=[e for e in events if e['event']=='stage'];end=next((e for e in reversed(events) if e['event']=='run_end'),None);stop=end or now();spans={e['span']:e for e in events if e['event']=='span_start'};ends={e['span']:e for e in events if e['event']=='span_end'}
  merged={}
  def union(intervals):
   total=0;last=None
   for a,b in sorted(intervals):
    if last is None:last=[a,b]
    elif a<=last[1]:last[1]=max(last[1],b)
    else:total+=last[1]-last[0];last=[a,b]
   return total+(last[1]-last[0] if last else 0)
  for i,p in enumerate(phases):
   a=p['epoch'];b=phases[i+1]['epoch'] if i+1<len(phases) else stop['epoch'];active=[];explicit=[];n=0;ops=0;retries=0;errors=0
   for sid,s in spans.items():
    e=ends.get(sid)
    if e is None:continue
    in_stage=a<=s['epoch']<b if i+1<len(phases) else a<=s['epoch']<=b
    if in_stage:n+=1;ops+=s.get('operations',0);retries+=bool(s.get('retry'));errors+=e.get('status')=='error'
    x=max(a,s['epoch']);y=min(b,e['epoch'])
    if y<=x:continue
    (explicit if s['kind'] in ('explicit_wait','user_wait') else active).append((x,y))
   known=union(active+explicit)
   row={'wall_seconds':b-a,'instrumented_seconds':union(active),'explicit_wait_seconds':union(explicit),'intercall_unclassified_seconds':max(0,b-a-known),'tool_spans':n,'declared_operations':ops,'retry_spans':retries,'error_spans':errors}
   if p['stage'] in merged:
    agg=merged[p['stage']];agg['visits']+=1
    for k,v in row.items():agg[k]+=v
   else:merged[p['stage']]={'stage':p['stage'],'label':p['label'],'visits':1,**row}
  out=[]
  for row in merged.values():
   for k in ('wall_seconds','instrumented_seconds','explicit_wait_seconds','intercall_unclassified_seconds'):row[k]=round(row[k],3)
   out.append(row)
  first=round(phases[0]['epoch']-starts[0]['epoch'],3) if phases else None
  return {'completed':end is not None,'status':end.get('status') if end else 'running','start':starts[0]['iso'],'end':stop['iso'],'wall_seconds':round(stop['epoch']-starts[0]['epoch'],3),'start_to_first_stage_seconds':first,'stages':out,'unclosed_spans':[sid for sid in spans if sid not in ends],'notes':['阶段墙钟包含工具等待与调用间隔，分项不得与墙钟重复相加。','instrumented仅表示包围的API/CLI/离线代码耗时，不包括宿主调度前后。','未分类间隔含模型处理、调度和未埋点等待；不等于纯思考耗时。','declared_operations为调用者声明动作数量，不证明动作成功。','缺阶段应标未执行，不补估算时间；用户接管/重试应单独标注。','同名阶段回访按首次出现顺序合并累计，visits为进入次数；start_to_first_stage_seconds为首个阶段距开始间隔，无阶段为null。']}
def main():
 p=argparse.ArgumentParser();p.add_argument('action',choices=['start','stage','finish','report']);p.add_argument('--log',required=True);p.add_argument('--name');p.add_argument('--output');a=p.parse_args();t=Timer(a.log)
 if a.action=='start':o=t.start(description=a.name)
 elif a.action=='stage':o=t.stage(a.name)
 elif a.action=='finish':o=t.finish(a.name or 'unknown')
 else:o=t.report()
 if a.output:Path(a.output).write_text(json.dumps(o,ensure_ascii=False,indent=2),encoding='utf-8')
 print(json.dumps(o,ensure_ascii=False))
if __name__=='__main__':main()
