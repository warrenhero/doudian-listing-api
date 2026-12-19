#!/usr/bin/env python3
"""Offline whole-style size assistant and conditional detail-media planning. No writes/network."""
import argparse,copy,json,re
from pathlib import Path

class LayoutError(ValueError):pass
SIZE_ORDER=['XXXS','XXS','XS','S','M','L','XL','XXL','XXXL','4XL','5XL','6XL']
DETAIL_ORDER=['model_size','logo','hint','detail','warranty','presale','washing','care']
ROLE_ALIASES={'notice':'hint','tip':'hint','prompt':'hint','care_cover':'care','material_care':'care'}
IGNORED_DETAIL_ROLES={'fur_notice'}
CARE_ROLE_RANK={'care':0,'care_cover':0,'material_care':1}
def _canonical_role(role):
 if not isinstance(role,str):return None
 if role in DETAIL_ORDER:return role
 return ROLE_ALIASES.get(role)
def _resolve_order(raw):
 if raw is None:return list(DETAIL_ORDER)
 if not isinstance(raw,list):raise LayoutError('图序规则必须是角色列表')
 order=[]
 for role in raw:
  if isinstance(role,str) and role in IGNORED_DETAIL_ROLES:continue
  canonical=_canonical_role(role)
  if canonical is None:raise LayoutError('图序规则含未知图片角色：'+str(role))
  if canonical in order:raise LayoutError('图序规则重复角色：'+str(role))
  order.append(canonical)
 if len(order)!=len(DETAIL_ORDER) or set(order)!=set(DETAIL_ORDER):
  raise LayoutError('图序规则必须完整覆盖商详 8 步角色：'+','.join(DETAIL_ORDER))
 return order
def size_key(row):return row.get('size') or row.get('spec',{}).get('尺码') or row.get('spec',{}).get('尺码大小')
def fact_ok(f):return isinstance(f,dict) and f.get('source_ref') and f.get('origin') in ('customer','customer_confirmed','approved_warehouse') and f.get('nature')=='real'
def range_value(f,unit):
 if not fact_ok(f) or f.get('unit')!=unit:raise LayoutError('区间缺真实来源或单位')
 a=f.get('value')
 if not isinstance(a,list) or len(a)!=2 or any(isinstance(x,bool) or not isinstance(x,(int,float)) for x in a) or not 0<a[0]<a[1]:raise LayoutError('区间须真实递增两端点，不取中点')
 return copy.deepcopy(a)
def style_sizes(packet):
 if packet.get('full_style_skus_complete') is not True or not packet.get('full_style_source_ref'):
  return {'ready':False,'rows':[],'gaps':[{'field':'尺码助手全码','reason':'需读取本款全部SKU，不从本次售卖SKU推全码'}]}
 source=packet.get('full_style_skus',[])
 if not isinstance(source,list) or not source:raise LayoutError('本款完整SKU集合为空')
 grouped={};gaps=[]
 for row in source:
  if row.get('style_key')!=packet.get('style_key') or not row.get('spec_source_ref'):raise LayoutError('全码有其他款/缺规格来源')
  s=size_key(row)
  if not isinstance(s,str) or not s:raise LayoutError('全码缺尺码')
  target={'size':s,'spec_source_refs':[row['spec_source_ref']]}
  for key,unit in [('height_range','cm'),('weight_range','斤')]:
   f=row.get(key)
   if f is not None:target[key]={'value':range_value(f,unit),'unit':unit,'source_ref':f['source_ref']}
   else:gaps.append({'field':'尺码助手:'+s+':'+key,'reason':'缺本款数据/已确认模板，留该参数空，不取其他款实测'})
  if s in grouped:
   old=grouped[s]
   for key in ('height_range','weight_range'):
    if old.get(key,{}).get('value')!=target.get(key,{}).get('value'):raise LayoutError('同款同码不同颜色推荐区间冲突，先确认是否分色表')
   old['spec_source_refs']+=target['spec_source_refs']
  else:grouped[s]=target
 order=packet.get('size_order')
 if order is not None:
  if not packet.get('size_order_source_ref') or len(order)!=len(set(order)) or set(order)!=set(grouped):raise LayoutError('客户尺码序必须覆盖本款全码且有来源')
 elif all(s in SIZE_ORDER for s in grouped):order=sorted(grouped,key=SIZE_ORDER.index)
 elif all(re.fullmatch(r'\d+(?:\.\d+)?',s) for s in grouped):order=sorted(grouped,key=float)
 else:return {'ready':False,'rows':list(grouped.values()),'gaps':gaps+[{'field':'尺码助手顺序','reason':'混合/未知尺码体系，询问由小到大顺序'}]}
 sell=[size_key(r) for r in packet.get('skus',[])]
 if any(s not in grouped for s in sell):raise LayoutError('售卖尺码不在本款完整尺码集合')
 return {'ready':True,'rows':[grouped[s] for s in order],'gaps':gaps,'source_ref':packet['full_style_source_ref'],'sale_sku_unchanged':True}
def sizes(packet):
 """Assistant rows follow exact requested sale SKU sizes; whole-style facts stay separate."""
 sale=packet.get('skus',[])
 if not sale:return {'ready':False,'rows':[],'gaps':[{'field':'尺码助手','reason':'本次售卖SKU无尺码，按当前类目是否适用核验'}],'scope':'sale_sku_sizes'}
 source=[]
 full=packet.get('full_style_skus',[])
 for row in sale:
  s=size_key(row)
  if not s:return {'ready':False,'rows':[],'gaps':[{'field':'尺码助手','reason':'本次SKU未明确尺码'}],'scope':'sale_sku_sizes'}
  if not row.get('spec_source_ref'):raise LayoutError('本次SKU缺规格来源')
  target=copy.deepcopy(row);target['style_key']=packet['style_key']
  matches=[x for x in full if x.get('style_key')==packet['style_key'] and size_key(x)==s and x.get('spec')==row.get('spec')]
  if len(matches)>1:raise LayoutError('全款与本次SKU事实配对不唯一')
  if matches:
   for key in ('height_range','weight_range'):
    if target.get(key) is None and matches[0].get(key) is not None:target[key]=copy.deepcopy(matches[0][key])
  source.append(target)
 q=copy.deepcopy(packet);q['full_style_skus']=source;q['full_style_skus_complete']=True;q['full_style_source_ref']=';'.join(x['spec_source_ref'] for x in sale)
 if q.get('size_order') is not None:q['size_order']=[s for s in q['size_order'] if s in {size_key(x) for x in source}]
 o=style_sizes(q);o['scope']='sale_sku_sizes';return o

def media(packet):
 items=packet.get('media_assets',[]);selected=[];gaps=[];seen=set();colors=packet.get('all_style_colors')
 if not isinstance(colors,list) or not colors or not packet.get('all_style_colors_complete') or not packet.get('all_style_colors_source_ref'):
  return {'ready':False,'ordered':[],'gaps':[{'field':'图文首图','reason':'需本款全部颜色，不从本次售卖颜色推单色/多色'}]}
 order=_resolve_order(packet.get('detail_order',DETAIL_ORDER))
 for role in order:
  candidates=[x for x in items if _canonical_role(x.get('role'))==role]
  if role=='logo':candidates=[x for x in candidates if x.get('layout')==('single' if len(colors)==1 else 'multi')]
  valid=[]
  for x in candidates:
   reason=None
   if not x.get('hash') or not x.get('source_ref'):reason='缺附件原件/来源'
   elif x.get('scope')=='template':reason='模板示例不能当本款事实'
   elif role in ('logo','detail','model_size') and x.get('scope')!='style':reason='商品/模特尺码图须属于本款，不接受通用模板'
   elif role=='logo' and set(x.get('colors',[]))!=set(colors):reason='Logo首图颜色未覆盖本款全部颜色'
   elif x.get('scope')=='style' and x.get('style_key')!=packet['style_key']:reason='不是本款图片'
   elif x.get('scope') not in ('style','common'):reason='未明确素材作用域'
   elif x.get('enabled') is not True:reason='未启用'
   elif x.get('brands') and packet.get('brand') not in x['brands'] and not x.get('brand_use_confirmation_ref'):reason='图片品牌与本款品牌不符，待确认用途，不改商品品牌'
   elif x.get('requires_shipping_insurance') and packet.get('shipping_insurance_confirmed') is not True:reason='含赠送运费险承诺，真实服务未确认'
   elif x.get('materials') and not set(x['materials']).intersection(packet.get('confirmed_materials',[])):reason='不适用本款已确认材质'
   elif x.get('scope')=='common' and not x.get('use_authorization_ref'):reason='缺客户对该通用图适用规则的确认'
   if reason:gaps.append({'field':'图文:'+role,'source_ref':x.get('source_ref'),'reason':reason});continue
   if x['hash'] not in seen:valid.append(x);seen.add(x['hash'])
  if len(valid)>1:
   if role=='detail':
    if any(not isinstance(x.get('source_order'),int) for x in valid):raise LayoutError('多张同用途图片必须有客户来源顺序')
    valid.sort(key=lambda x:x['source_order'])
   elif role=='care':
    if all(isinstance(x.get('source_order'),int) for x in valid):valid.sort(key=lambda x:x['source_order'])
    else:
     ranks=[CARE_ROLE_RANK.get(x.get('role')) for x in valid]
     if any(r is None for r in ranks) or len(set(ranks))!=len(ranks):raise LayoutError('多张养护图必须有客户来源顺序或明确首页/材质区分')
     valid.sort(key=lambda x:CARE_ROLE_RANK.get(x.get('role'),0))
   else:raise LayoutError('同用途多候选不能取首条: '+role)
  selected+=valid
  if not valid:gaps.append({'field':'图文:'+role,'reason':'缺适用图片，本次草稿先不放，回写客户图片待补栏'})
 return {'ready':True,'ordered':[dict(x,target_order=i+1) for i,x in enumerate(selected)],'gaps':gaps,'missing_images_do_not_block_draft':True,'auto_generate_images':False}
def main():
 p=argparse.ArgumentParser();p.add_argument('--input',required=True);p.add_argument('--output',required=True);a=p.parse_args();d=json.loads(Path(a.input).read_text(encoding='utf-8'));o={'size_assistant':sizes(d),'detail_media':media(d)}
 with Path(a.output).open('x',encoding='utf-8') as f:json.dump(o,f,ensure_ascii=False,indent=2)
if __name__=='__main__':main()
