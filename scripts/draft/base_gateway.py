"""Official Lark CLI read/bind helpers and offline merge plans. No implicit writes."""
import errno, json, os, shutil, subprocess, threading, time, uuid
from contextlib import contextmanager
from pathlib import Path
class BaseError(ValueError):pass
class LockTimeout(TimeoutError):
 """状态文件锁等待超时。"""
_DEFAULT_LOCK_TIMEOUT = 10.0
_LOCK_GUARD = threading.Lock()
_PROCESS_LOCKS = {}
_THREAD_STATE = threading.local()
def _thread_depths():
 depths = getattr(_THREAD_STATE, 'depths', None)
 if depths is None:
  depths = {}
  _THREAD_STATE.depths = depths
 return depths
def _process_lock(key):
 with _LOCK_GUARD:
  lock = _PROCESS_LOCKS.get(key)
  if lock is None:
   lock = threading.Lock()
   _PROCESS_LOCKS[key] = lock
  return lock
if os.name == 'nt':
 import msvcrt
 def _try_lock_fd(fd):
  os.lseek(fd, 0, os.SEEK_SET)
  try:
   msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
   return True
  except OSError as exc:
   if exc.errno in (errno.EACCES, errno.EAGAIN, errno.EDEADLK) or getattr(exc, 'winerror', None) in (33, 36):
    return False
   raise
 def _unlock_fd(fd):
  os.lseek(fd, 0, os.SEEK_SET)
  msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
else:
 import fcntl
 def _try_lock_fd(fd):
  try:
   fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
   return True
  except OSError as exc:
   if exc.errno in (errno.EACCES, errno.EAGAIN):
    return False
   raise
 def _unlock_fd(fd):
  fcntl.flock(fd, fcntl.LOCK_UN)
@contextmanager
def exclusive_file_lock(path, timeout=_DEFAULT_LOCK_TIMEOUT, poll_interval=0.02):
 """可重入的同进程 + 跨进程文件锁；等待超时抛出 LockTimeout。"""
 timeout = max(0.0, float(timeout))
 lock_path = Path(str(path) + '.lock')
 lock_path.parent.mkdir(parents=True, exist_ok=True)
 key = os.path.normcase(os.path.abspath(str(lock_path)))
 depths = _thread_depths()
 reentrant = depths.get(key, 0) > 0
 lock = fd = None
 if not reentrant:
  deadline = time.monotonic() + timeout
  lock = _process_lock(key)
  if not lock.acquire(timeout=max(0.0, deadline - time.monotonic())):
   raise LockTimeout(f'等待文件锁超时（{timeout:g}秒）：{lock_path}')
  try:
   fd = os.open(lock_path, os.O_CREAT | os.O_RDWR, 0o600)
   if os.fstat(fd).st_size == 0:
    os.lseek(fd, 0, os.SEEK_SET)
    os.write(fd, b'\0')
   while not _try_lock_fd(fd):
    if time.monotonic() >= deadline:
     raise LockTimeout(f'等待文件锁超时（{timeout:g}秒）：{lock_path}')
    time.sleep(min(poll_interval, max(0.001, deadline - time.monotonic())))
  except BaseException:
   if fd is not None:
    try:
     os.close(fd)
    except OSError:
     pass
   lock.release()
   raise
 depths[key] = depths.get(key, 0) + 1
 try:
  yield
 finally:
  depth = depths.get(key, 1) - 1
  if depth > 0:
   depths[key] = depth
  else:
   depths.pop(key, None)
   if not reentrant:
    try:
     _unlock_fd(fd)
    finally:
     try:
      os.close(fd)
     except OSError:
      pass
     lock.release()
def atomic_write_text(path, text, encoding='utf-8'):
 """唯一临时文件写入后 os.replace，失败保留旧文件并清理临时文件。"""
 path = Path(path)
 path.parent.mkdir(parents=True, exist_ok=True)
 data = text.encode(encoding) if isinstance(text, str) else bytes(text)
 while True:
  tmp = path.with_name(f'.{path.name}.{os.getpid()}.{threading.get_ident()}.{uuid.uuid4().hex}.tmp')
  try:
   fd = os.open(tmp, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
   break
  except FileExistsError:
   continue
 try:
  try:
   stream = os.fdopen(fd, 'wb')
  except BaseException:
   os.close(fd)
   raise
  with stream:
   stream.write(data)
  for attempt in range(20):
   try:
    os.replace(tmp, path)
    tmp = None
    return
   except PermissionError:
    if attempt == 19:
     raise
    time.sleep(0.01)
 finally:
  if tmp is not None:
   try:
    tmp.unlink()
   except OSError:
    pass
TIMEOUT = 60
def _default_run(argv):
 exe=shutil.which(argv[0])  # Windows 下 lark-cli 常为 .cmd
 if exe:argv=[exe,*argv[1:]]
 try:
  return subprocess.run(argv,capture_output=True,text=True,encoding='utf-8',errors='replace',timeout=TIMEOUT)
 except (OSError,subprocess.TimeoutExpired) as exc:
  raise BaseError(f'lark-cli 调用失败：{exc}') from exc
def read_rows(base,table,filter_json=None,exec=_default_run):
 result=[];offset=0
 while True:
  args=['lark-cli','base','+record-list','--base-token',base,'--table-id',table,'--as','user','--format','json','--limit','200','--offset',str(offset)]
  if filter_json is not None:args+=['--filter-json',json.dumps(filter_json,ensure_ascii=False)]
  p=exec(args)
  if p.returncode:raise BaseError(p.stderr or p.stdout or f'lark-cli 退出码 {p.returncode}')
  try:
   d=json.loads(p.stdout)
  except ValueError as exc:
   raise BaseError(f'lark-cli 输出不是 JSON: {p.stdout[:200]}') from exc
  if not isinstance(d,dict) or d.get('ok') is not True:raise BaseError(d)
  try:
   v=d['data'];ids=v['record_id_list'];rows=v['data'];names=v['fields']
   if len(ids)!=len(rows) or len(v['field_id_list'])!=len(names):raise BaseError('Base矩阵身份/字段映射不完整')
   safe_names=[n if names.count(n)==1 else v['field_id_list'][i] for i,n in enumerate(names)]
   result += [dict(zip(safe_names,row),record_id=rid) for row,rid in zip(rows,ids)]
   if not v['has_more']:return result
   if not rows:raise BaseError('分页无推进')
  except (KeyError,TypeError) as exc:
   raise BaseError(f'Base 返回结构异常：{exc}') from exc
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
