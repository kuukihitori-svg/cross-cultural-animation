"""Full-frame-number waist close-ups: v1 on the left, white revision on the right."""
from pathlib import Path
import argparse,json,hashlib,math
import numpy as np
from PIL import Image,ImageDraw,ImageFont,ImageOps
from render_colour_samples import render_pair,checker
def read(p):return json.loads(p.read_text(encoding='utf-8'))
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def main():
    ap=argparse.ArgumentParser();ap.add_argument('--library',default='丽兹素材库');ap.add_argument('--sample-dir',default='校色样片/v2',help='Directory relative to --library');args=ap.parse_args()
    library=Path(args.library).resolve();sample=(library/args.sample_dir).resolve();prev=library/'校色样片/v1'
    if not sample.is_relative_to(library):raise ValueError('Sample directory must stay under --library')
    index=read(sample/'样片索引.json')
    revision=index.get('version')
    if revision not in (2,3,4) or index.get('status')!='sample_pending_user_confirmation':raise ValueError('Expected version 2, 3 or 4 pending-confirmation sample index')
    cfg_path=sample/'裙子蒙版配置.json'
    if revision==4 and not cfg_path.is_file():cfg_path=library/'校色样片/v3/裙子蒙版配置.json'
    cfg=read(cfg_path)
    if [c['id'] for c in index['clips']]!=['LZ001','LZ009','LZ014']:raise ValueError('Expected LZ001, LZ009, LZ014 in order')
    manifest={'version':revision,'pair_order':f'left v1, right v{revision}','frame_pair_count':363,'view_config_sha256':sha(cfg_path),'clips':[]}
    font=ImageFont.truetype('C:/Windows/Fonts/msyh.ttc',18)
    for c in index['clips']:
        cid=c['id'];meta=read(sample/c['rgba_directory']/'metadata.json');t=meta['transform']
        if c['frame_count']!=121 or [f['frame'] for f in c['frames']]!=list(range(1,122)):raise ValueError(f'{cid}: expected complete ordered 121-frame sample')
        config=cfg['clips'][cid];keys=sorted(map(int,config['keyframes']))
        dest=sample/'审阅/腰部全帧对照'/cid;dest.mkdir(parents=True,exist_ok=True)
        record={'id':cid,'frame_count':121,'pages':[],'frames':[]}
        for page in range(11):
            sheet=Image.new('RGB',(1400,942),(250,248,252));d=ImageDraw.Draw(sheet)
            d.text((18,12),f'{cid} 腰尖/衣摆逐帧近景 · 左v1 右v{revision} · {page+1}/11',font=font,fill=(45,32,70))
            for slot,n in enumerate(range(page*12+1,min(122,page*12+13))):
                before=max(k for k in keys if k<=n);after=min(k for k in keys if k>=n)
                q=0 if before==after else (n-before)/(after-before)
                pts=np.asarray(config['keyframes'][str(before)]['jacket_hem_polyline'])*(1-q)+np.asarray(config['keyframes'][str(after)]['jacket_hem_polyline'])*q
                pts=pts*t['scale']+np.asarray(t['translation'])
                lo=pts.min(axis=0);hi=pts.max(axis=0)
                box=(int(lo[0])-12,int(lo[1])-34,int(hi[0])+13,int(hi[1])+45)
                name=f'frame_{n:06d}.png';paths=[prev/'人物透明序列'/cid/name,sample/c['rgba_directory']/name]
                x=18+(slot%3)*461;y=50+(slot//3)*220
                d.text((x,y),f'#{n:06d}  {c["frames"][n-1]["time_sec"]:.3f}s',font=font,fill=(52,40,65))
                for i,p in enumerate(paths):
                    im=Image.open(p).convert('RGBA').crop(box);thumb=ImageOps.contain(im,(218,183),Image.Resampling.LANCZOS)
                    bg=checker(220,185);bg.paste(thumb,((220-thumb.width)//2,(185-thumb.height)//2),thumb.getchannel('A'))
                    sheet.paste(bg,(x+i*224,y+27))
                # Keep the historical right-side field name for the common review schema.
                record['frames'].append({'frame':n,'bbox':list(box),'v1_sha256':sha(paths[0]),'v2_sha256':sha(paths[1]),'page':page+1})
            path=dest/f'page_{page+1:03d}.jpg';sheet.save(path,quality=95,subsampling=0)
            record['pages'].append({'page':page+1,'path':path.relative_to(sample).as_posix(),'sha256':sha(path),'start_frame':page*12+1,'end_frame':min(121,page*12+12)})
        manifest['clips'].append(record)
        print(cid,'121 waist pairs, 11 close-up pages',flush=True)
    p=sample/'审阅/腰部manifest.json';p.write_text(json.dumps(manifest,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
if __name__=='__main__':main()
