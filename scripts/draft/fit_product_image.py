#!/usr/bin/env python3
"""保真尺寸适配：等比重采样并留白，不重绘、不增强不存在细节。"""
import argparse,hashlib,json
from pathlib import Path
from PIL import Image,ImageOps

def adapt(source,output,side=1000):
    if output.exists(): raise ValueError('输出已存在，保留原版本')
    before=hashlib.sha256(source.read_bytes()).hexdigest()
    with Image.open(source) as im:
        im=ImageOps.exif_transpose(im).convert('RGB');old=im.size
        # 只用源比例重采样；白色留边不改变主体几何形态。
        fitted=ImageOps.contain(im,(side,side),method=Image.Resampling.LANCZOS)
        canvas=Image.new('RGB',(side,side),'white')
        offset=((side-fitted.width)//2,(side-fitted.height)//2)
        canvas.paste(fitted,offset);canvas.save(output,'JPEG',quality=95)
    assert hashlib.sha256(source.read_bytes()).hexdigest()==before
    return {'source':str(source),'source_sha256':before,'source_size':old,'output':str(output),
            'output_size':[side,side],'subject_size':fitted.size,'offset':offset,
            'output_sha256':hashlib.sha256(output.read_bytes()).hexdigest(),'bytes':output.stat().st_size,
            'method':'lanczos_contain_white_padding','restored_detail':False,'production_approved':False}

def main():
    p=argparse.ArgumentParser();p.add_argument('--source',required=True);p.add_argument('--output',required=True);p.add_argument('--side',type=int,default=1000)
    a=p.parse_args();print(json.dumps(adapt(Path(a.source),Path(a.output),a.side),ensure_ascii=False))
if __name__=='__main__':main()
