#!/usr/bin/env python3
"""Create a sourced size-reference image; no invented measurements or browser writes."""
import argparse,json,math
from pathlib import Path

def validate(data):
 cols=data.get('columns');rows=data.get('rows')
 if not isinstance(cols,list) or not cols or not isinstance(rows,list) or not rows:raise ValueError('缺尺码列或实际数据')
 keys=[x['key'] for x in cols]
 if len(set(keys))!=len(keys) or not all(x.get('label') for x in cols):raise ValueError('重复列或无标签')
 for row in rows:
  if not row.get('size') or not row.get('source_ref'):raise ValueError('行缺尺码或来源')
  for c in cols:
   v=row.get(c['key'])
   if v is None:raise ValueError('模板必需字段缺失，先补资料')
   if c.get('unit'):
    vals=v if isinstance(v,list) else [v]
    if len(vals)>2 or not vals or any(isinstance(x,bool) or not isinstance(x,(int,float)) or not math.isfinite(float(x)) or x<=0 for x in vals):raise ValueError('量值非法')
    if len(vals)==2 and vals[0]>vals[1]:raise ValueError('区间倒置')
   elif not isinstance(v,str):raise ValueError('文本列类型错误')
 return cols,rows

def render(data,output,font_path):
 from PIL import Image,ImageDraw,ImageFont
 cols,rows=validate(data)
 target=Path(output)
 if target.exists():raise FileExistsError('不覆盖已生成图片')
 if not Path(font_path).is_file():raise ValueError('缺真实中文字体路径')
 width=1000;pad=40;col_width=(width-2*pad)/len(cols);head=170;row_h=70;height=head+row_h*(len(rows)+1)+90
 im=Image.new('RGB',(width,height),'white');d=ImageDraw.Draw(im)
 title=ImageFont.truetype(font_path,32);f=ImageFont.truetype(font_path,23);small=ImageFont.truetype(font_path,19)
 d.text((pad,32),data.get('title','尺码参考'),font=title,fill='#151515')
 d.text((pad,88),data.get('style_key',''),font=small,fill='#444444')
 for i,c in enumerate(cols):
  x=pad+i*col_width;label=c['label']+(f"({c['unit']})" if c.get('unit') else '')
  d.rectangle((x,head,x+col_width,head+row_h),fill='#ededed',outline='#b0b0b0');d.text((x+10,head+20),label,font=f,fill='#111111')
 for j,row in enumerate(rows):
  y=head+(j+1)*row_h
  for i,c in enumerate(cols):
   x=pad+i*col_width;v=row[c['key']];text='–'.join(str(z) for z in v) if isinstance(v,list) else str(v)
   d.rectangle((x,y,x+col_width,y+row_h),outline='#b0b0b0');d.text((x+10,y+20),text,font=f,fill='#222222')
 d.text((pad,height-60),data.get('note','数据仅供选码参考，实测参数以本款资料为准'),font=small,fill='#555555')
 # Refuse rather than silently clip overly long headers/values.
 for c in cols:
  label=c['label']+(f"({c['unit']})" if c.get('unit') else '')
  if d.textlength(label,font=f)>col_width-20:raise ValueError('字段标题超宽，需调整模板')
 for row in rows:
  for c in cols:
   v=row[c['key']];text='–'.join(str(z) for z in v) if isinstance(v,list) else str(v)
   if d.textlength(text,font=f)>col_width-20:raise ValueError('字段文本超宽，需调整模板')
 im.save(target,'PNG');return {'path':str(target),'width':width,'height':height,'mock':data.get('mock') is True}

def main():
 p=argparse.ArgumentParser();p.add_argument('--input',required=True);p.add_argument('--output',required=True);p.add_argument('--font',required=True);a=p.parse_args();print(json.dumps(render(json.loads(Path(a.input).read_text(encoding='utf-8')),a.output,a.font),ensure_ascii=False))
if __name__=='__main__':main()
