#!/usr/bin/env python3
"""Offline expansion of an explicitly accepted customer business profile; no writes/network."""
import argparse,copy,hashlib,json,re
from decimal import Decimal,InvalidOperation
from pathlib import Path

PROFILE=Path(__file__).resolve().parents[2]/'references/draft/ange-business-profile.json'
class RuleError(ValueError):pass

def fingerprint(x):
 return hashlib.sha256(json.dumps(x,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()).hexdigest()

def profile_fact(value,unit,source,version):
 out={'value':value,'origin':'customer_confirmed','nature':'real','source_ref':source,'business_rule_version':version}
 if unit:out['unit']=unit
 return out

def weight_range(text):
 if not isinstance(text,str):raise RuleError('体重原值必须文本')
 m=re.fullmatch(r'\s*(\d+(?:\.\d+)?)\s*[-~～—–]\s*(\d+(?:\.\d+)?)\s*斤\s*(.*?)\s*',text)
 if not m:raise RuleError('没有可解析的体重斤区间，不猜中点或范围')
 lo,hi=float(m[1]),float(m[2])
 if lo<=0 or hi<lo:raise RuleError('体重区间非法')
 return [int(x) if x.is_integer() else x for x in (lo,hi)]

def height_exception(obj):
 if not isinstance(obj,dict) or not obj.get('source_ref'):raise RuleError('本款身高例外缺来源')
 if obj.get('unit')!='cm':raise RuleError('本款身高例外单位必须为cm')
 vals=obj.get('value')
 if not isinstance(vals,list) or len(vals)!=2:raise RuleError('本款身高例外必须完整区间')
 nums=[]
 for x in vals:
  if isinstance(x,bool):raise RuleError('本款身高例外数值非法')
  try:n=Decimal(str(x))
  except (InvalidOperation,ValueError):raise RuleError('本款身高例外数值非法')
  if not n.is_finite():raise RuleError('本款身高例外数值非法')
  nums.append(n)
 if nums[0]>=nums[1]:raise RuleError('本款身高例外区间必须递增')

def apply(data,profile=None):
 profile=profile or data.get('customer_profile')
 if not isinstance(profile,dict):raise RuleError('每次从客户Base取得已确认profile；本地种子不作运行默认')
 consent=data.get('profile_acceptance',{})
 if consent.get('enabled') is not True or consent.get('profile')!=profile['profile'] or consent.get('version')!=profile['version'] or not consent.get('source_ref') or consent.get('shop')!=data.get('shop'):
  raise RuleError('缺当前客户对安歌业务策略/准确店铺的明确采用，不默认跨客户套用')
 if not data.get('style_key') or data.get('mode')!='draft_only':raise RuleError('仅指定款式的草稿任务')
 if consent.get('price_and_code_linkage_disclosed') is not True:raise RuleError('草稿价和商家编码现有库存关联尚未说明')
 result=copy.deepcopy(data);v=profile['version'];origin=consent['source_ref'];gaps=[];seen=[]
 for row in result.get('skus',[]):
  spec=row.get('spec',{});code=row.get('product_code')
  if code is not None and not isinstance(code,str):raise RuleError('商品编码必须保留文本')
  if code:
   if code in seen:raise RuleError('重复商品编码，停止配对')
   seen.append(code)
   if not row.get('product_code_source_ref'):raise RuleError('商品编码缺实际单元格来源')
   row['merchant_code']=profile_fact(code,None,row['product_code_source_ref'],v)
   row['merchant_code']['linkage_confirmed']=True
   row['merchant_code']['authorization_ref']=origin
  else:gaps.append({'field':'商家编码','spec':spec,'reason':'缺商品编码来源，主动询问'})
  row['source_price']=copy.deepcopy(row.get('price'))
  row['price']=profile_fact(profile['draft_price']['value'],'CNY',origin,v)
  size=spec.get('尺码') or spec.get('尺码大小')
  raw=row.get('weight_raw');ref=row.get('weight_source_ref')
  if row.get('weight_range'):
   if not isinstance(row['weight_range'],dict) or not row['weight_range'].get('source_ref') or row['weight_range'].get('unit')!='斤':raise RuleError('本款体重例外缺来源/单位')
   wr=row['weight_range']['value']
   if not isinstance(wr,list) or len(wr)!=2:raise RuleError('本款体重例外必须完整区间')
   if not row.get('size_remark'):
    row['size_remark']=profile_fact(f'{wr[0]}-{wr[1]}斤 '+profile['size']['remark'],None,row['weight_range']['source_ref'],v)
  elif raw:
   if not ref:raise RuleError('体重缺单元格来源')
   row['size_remark']=profile_fact(raw,None,ref,v)
   row['weight_range']=profile_fact(weight_range(raw),'斤',ref,v)
  elif size in profile['size']['weight_template_jin'] and consent.get('size_template_confirmed') is True:
   wr=profile['size']['weight_template_jin'][size]
   row['weight_range']=profile_fact(wr,'斤',origin,v)
   row['size_remark']=profile_fact(f'{wr[0]}-{wr[1]}斤 '+profile['size']['remark'],None,origin,v)
  else:gaps.append({'field':'推荐体重','spec':spec,'reason':'本款源表与已确认模板均缺，主动询问'})
  if row.get('height_range'):
   height_exception(row['height_range'])
  elif consent.get('height_template_confirmed') is True:
   row['height_range']=profile_fact(profile['size']['height_range_cm'],'cm',origin,v)
  else:gaps.append({'field':'尺码助手身高','spec':spec,'reason':'待确认155-175cm模板或本款例外'})
 if 'full_style_skus' in data:
  all_packet=copy.deepcopy(data);all_packet.pop('full_style_skus');all_packet['skus']=copy.deepcopy(data['full_style_skus'])
  expanded=apply(all_packet,profile)
  result['full_style_skus']=expanded['skus']
  gaps.extend(expanded['business_rule_gaps'])
 result['business_rule_version']=v;result['business_rule_gaps']=gaps
 result['profile_hash']=fingerprint(profile)
 return result

def main():
 a=argparse.ArgumentParser();a.add_argument('--input',required=True);a.add_argument('--output',required=True);p=a.parse_args()
 out=apply(json.loads(Path(p.input).read_text(encoding='utf-8')))
 with Path(p.output).open('x',encoding='utf-8') as f:json.dump(out,f,ensure_ascii=False,indent=2)
 print('business rules prepared offline; no webpage or Base writes')
if __name__=='__main__':main()
