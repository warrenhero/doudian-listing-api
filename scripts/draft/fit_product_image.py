#!/usr/bin/env python3
"""保真尺寸适配：等比重采样并留白，不重绘、不增强不存在细节。"""
import argparse,hashlib,json,os,secrets
from pathlib import Path
from PIL import Image,ImageOps

def _to_rgb(im):
    if im.mode in ('RGBA','LA') or 'transparency' in im.info:
        rgba=im.convert('RGBA')
        bg=Image.new('RGBA',rgba.size,(255,255,255,255))
        bg.alpha_composite(rgba)
        return bg.convert('RGB')
    return im.convert('RGB')

def adapt(source,output,side=1000):
    source=Path(source);output=Path(output)
    if output.exists(): raise ValueError('输出已存在，保留原版本')
    before=hashlib.sha256(source.read_bytes()).hexdigest()
    with Image.open(source) as im:
        im=ImageOps.exif_transpose(im);old=im.size
        rgb=_to_rgb(im)
        # 只用源比例重采样；白色留边不改变主体几何形态。
        fitted=ImageOps.contain(rgb,(side,side),method=Image.Resampling.LANCZOS)
        canvas=Image.new('RGB',(side,side),'white')
        offset=((side-fitted.width)//2,(side-fitted.height)//2)
        canvas.paste(fitted,offset)
        subject_size=fitted.size
    tmp=output.with_name(f'.{output.name}.{os.getpid()}.{secrets.token_hex(6)}.tmp')
    try:
        canvas.save(tmp,'JPEG',quality=95)
        if hashlib.sha256(source.read_bytes()).hexdigest()!=before:
            raise ValueError('源文件在处理期间发生变化，停止输出')
        os.replace(tmp,output)
    except BaseException:
        try:tmp.unlink()
        except OSError:pass
        raise
    return {'source':str(source),'source_sha256':before,'source_size':old,'output':str(output),
            'output_size':[side,side],'subject_size':subject_size,'offset':offset,
            'output_sha256':hashlib.sha256(output.read_bytes()).hexdigest(),'bytes':output.stat().st_size,
            'method':'lanczos_contain_white_padding','restored_detail':False,'production_approved':False}

def main():
    p=argparse.ArgumentParser();p.add_argument('--source',required=True);p.add_argument('--output',required=True);p.add_argument('--side',type=int,default=1000)
    a=p.parse_args();print(json.dumps(adapt(Path(a.source),Path(a.output),a.side),ensure_ascii=False))
if __name__=='__main__':main()
