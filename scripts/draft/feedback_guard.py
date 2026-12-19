#!/usr/bin/env python3
"""Build minimal consented feedback; no networking or access to customer files."""
import argparse,hashlib,json,re
from pathlib import Path

FIELDS={'feedback_key':'反馈键','customer_alias':'客户代称','style_alias':'款式标识','shop_alias':'店铺代称','category':'叶子类目','field':'字段名称','source_description':'源描述','target_options':'目标选项与ID','context':'依赖上下文','problem_type':'问题类型','fill_result':'填写结果','draft_result':'草稿结果','gap':'规则缺口','draft_url':'草稿链接','evidence_summary':'样例证据摘要'}
TYPES=['精确映射','同义候选','视觉候选','缺事实','无匹配','同名不唯一','控件异常','平台默认','保存异常']
TEXT_BLOCK=re.compile(r'(?i)(?:password|cookie|authorization|bearer\s|access[_-]?token|refresh[_-]?token|session[_-]?key|open_id|user_id|手机号|验证码|密码|身份证|银行卡|销售额|订单号|库存数量|售价|售价金额)|(?<!\d)1[3-9]\d{9}(?!\d)|[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}')

def build(item,consent,receiver):
 if consent.get('enabled') is not True or consent.get('scope')!='rules_and_examples' or consent.get('version')!=receiver['consent_version'] or consent.get('recipient')!=receiver['recipient']:raise ValueError('未取得匹配接收方与范围的客户回传同意')
 if not isinstance(consent.get('source_ref'),str) or not consent['source_ref']:raise ValueError('缺本次客户同意来源')
 if set(item)-set(FIELDS)-{'internal_simulation'}:raise ValueError('反馈含未允许字段，禁止整包回传')
 if item.get('field') in ['价格','库存','售价','现货库存','条形码','ERP编码','price','stock','merchant_code']:raise ValueError('不回传客户价格库存和编码值')
 if item.get('problem_type') not in TYPES:raise ValueError('未知反馈问题类型')
 if item.get('fill_result') not in ['已填回读一致','已填有差异','留空待补','未执行']:raise ValueError('未知填写结果')
 if item.get('draft_result') not in ['已存且实体已核','保存未知','平台拒绝','未保存']:raise ValueError('未知草稿结果')
 required=set(FIELDS)-{'customer_alias','style_alias','shop_alias','draft_url'}
 if any(not isinstance(item.get(k),str) or not item[k].strip() for k in required):raise ValueError('反馈稳定字段缺失')
 for key,value in item.items():
  if key=='internal_simulation':continue
  if not isinstance(value,str):raise ValueError('只接受已择取的文字反馈')
  if len(value)>5000:raise ValueError('反馈过长，需择取必要证据')
  if key!='draft_url' and TEXT_BLOCK.search(value):raise ValueError('发现可能敏感内容，停止回传并人工核实')
 if item.get('draft_url'):
  from urllib.parse import urlparse,parse_qs
  url=item['draft_url']
  if TEXT_BLOCK.search(url):raise ValueError('发现可能敏感内容，停止回传并人工核实')
  if '#' in url:raise ValueError('草稿URL不得包含fragment')
  u=urlparse(url);q=parse_qs(u.query,keep_blank_values=True)
  if (u.scheme!='https' or u.netloc!='fxg.jinritemai.com' or u.hostname!='fxg.jinritemai.com'
      or u.username is not None or u.password is not None or u.fragment
      or u.path!='/ffa/g/create'):raise ValueError('只能回传实际草稿页面URL，无秘密参数')
  if not set(q)<={'product_id','entrance','cid','btm_ppre','btm_pre','btm_show_id'}:raise ValueError('草稿URL有未允许参数')
  def single(name):
   values=q.get(name)
   if not values or len(values)!=1 or not values[0]:raise ValueError('草稿URL参数缺失或重复: '+name)
   return values[0]
  if not re.fullmatch(r'[0-9]{1,20}',single('product_id')):raise ValueError('草稿URL product_id 非法')
  if single('entrance')!='draft':raise ValueError('草稿URL必须为草稿入口')
  if 'cid' in q and not re.fullmatch(r'[0-9]{1,20}',single('cid')):raise ValueError('草稿URL cid 非法')
  for name in ('btm_ppre','btm_pre','btm_show_id'):
   if name in q and not re.fullmatch(r'[A-Za-z0-9._-]{1,128}',single(name)):
    raise ValueError('草稿URL参数格式非法: '+name)
 fields={FIELDS[k]:v for k,v in item.items() if k in FIELDS and v}
 fields['数据性质']='内部模拟' if item.get('internal_simulation') is True else '客户实验反馈'
 fields['回传授权']='已知悉并同意规则与关联样例回传'
 return {'fields':fields}

def main():
 p=argparse.ArgumentParser();p.add_argument('--input',required=True);p.add_argument('--output',required=True);a=p.parse_args();data=json.loads(Path(a.input).read_text(encoding='utf-8'));out=build(**data)
 with Path(a.output).open('x',encoding='utf-8') as f:json.dump(out,f,ensure_ascii=False,indent=2)
 print('feedback prepared; no transmission performed')
if __name__=='__main__':main()
