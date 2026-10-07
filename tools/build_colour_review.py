"""Build hash-bound, complete source/result review sheets for each full clip.

Review crops follow the annotated material only in this inspection artifact;
exported PNGs keep the original canvas, alpha and one fixed clip transform.
No review status is inferred from rendering sheets.
"""
from __future__ import annotations
import argparse
from datetime import datetime, timezone
from pathlib import Path
import math
import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageOps
from build_colour_library import read, write, sha
from build_boundary_review import font, checker

VIEWS = ('whole', 'head', 'upper', 'lower')
TITLES = {'whole':'完整动作', 'head':'头发、脸部与发辫',
          'upper':'上衣、腰尖、袖口与手部', 'lower':'裙褶、膝部、后裙与靴子'}
WIDTH, GAP, HEIGHT = 420, 12, {'whole':490, 'head':300, 'upper':320, 'lower':390}
PAGE_FRAMES = 12


def bounds(mask, fallback, size, pad=15):
    ys, xs = np.nonzero(mask)
    if not len(xs): return tuple(map(int, fallback))
    w,h = size
    return (max(0,int(xs.min())-pad),max(0,int(ys.min())-pad),
            min(w,int(xs.max())+pad+1),min(h,int(ys.max())+pad+1))


def boxes(target, cid, n, rgba, whole, approved):
    a=np.asarray(rgba)[...,3]>8; h,w=a.shape
    x0,y0,x1,y1=whole; span=y1-y0
    defaults={'head':(x0,y0,x1,int(y0+.36*span)),
              'upper':(x0,int(y0+.22*span),x1,int(y0+.66*span)),
              'lower':(x0,int(y0+.47*span),x1,y1)}
    if approved:
        # Pilot anatomy was already reviewed and accepted. These additional
        # review panels include all foreground in overlapping vertical bands.
        yy=np.arange(h)[:,None]
        return dict(whole=whole, **{v:bounds(a & (yy>=b[1]) & (yy<b[3]),b,(w,h))
                                   for v,b in defaults.items()})
    p=target/'.cache'/cid/'masks'/f'frame_{n:06d}.npz'
    with np.load(p) as z:
        rx0,ry0,rx1,ry1=map(int,z['roi_xyxy']); sl=np.s_[ry0:ry1,rx0:rx1]
        def union(roles):
            out=np.zeros((h,w),bool)
            for role in roles:
                key='material_'+role
                if key in z: out[sl] |= z[key]>.02
            return out & a
        head=union(('hair_crown','hair_mid','protected_face','protected_eyes'))
        torso=union(('jacket','cuffs','gloves','protected_white_bow','hair_tips'))
        lower=union(('skirt','brown_boot','navy_boot'))
        # Foreground outside an erroneous candidate outline stays visible.
        hb=bounds(head,defaults['head'],(w,h),22)
        tb=bounds(torso,defaults['upper'],(w,h),22)
        lb=bounds(lower,defaults['lower'],(w,h),22)
        yy=np.arange(h)[:,None]
        head |= a & (yy>=y0) & (yy<min(hb[3]+8,y0+.44*span))
        torso |= a & (yy>=max(y0+.17*span,tb[1]-12)) & (yy<tb[3]+10)
        lower |= a & (yy>=max(y0+.36*span,lb[1]-18)) & (yy<y1)
    return {'whole':tuple(whole),'head':bounds(head,hb,(w,h),12),
            'upper':bounds(torso,tb,(w,h),12),'lower':bounds(lower,lb,(w,h),12)}


def panel(rgba, box, height):
    thumb=ImageOps.contain(rgba.crop(box),(WIDTH,height),Image.Resampling.LANCZOS)
    result=checker(WIDTH,height)
    result.paste(thumb,((WIDTH-thumb.width)//2,(height-thumb.height)//2),thumb.getchannel('A'))
    return result


def build(library, cid, *, force=False):
    target=library/'统一校色/v1'; src=library/'人物透明序列'/cid
    new=target/'人物透明序列'/cid; mp=new/'metadata.json'; meta=read(mp)
    count=meta['source_frame_count']; nums=[r['frame'] for r in meta['frames']]
    if nums!=list(range(1,count+1)): raise ValueError(f'{cid}: all source frames must be exported first')
    approved=meta['generation']=='reuse_user_confirmed_v4'; dest=target/'审阅/全帧'/cid
    manifest=dest/'manifest.json'; ms=sha(mp)
    if manifest.exists() and not force:
        previous=read(manifest)
        if previous.get('sample_metadata_sha256')==ms and all(sha(target/p['path'])==p['sha256'] for p in previous['pages']):
            print(cid,'bound review sheets reused',flush=True); return
    report={'version':1,'clip_id':cid,'frame_count':count,'pair_order':'left original, right corrected',
            'generated_at':datetime.now(timezone.utc).isoformat(), 'review_status':'rendered_visual_review_required',
            'source_metadata_sha256':sha(src/'metadata.json'),'sample_metadata_sha256':ms,
            'layout':{'pairs_per_page':PAGE_FRAMES,'columns':2,'rows':6,'per_version_width_px':WIDTH},
            'views':list(VIEWS),'pages':[],'frames':[]}
    crop=tuple(meta['fixed_crop_bbox']); total=math.ceil(count/PAGE_FRAMES)
    for page in range(1,total+1):
        start=(page-1)*PAGE_FRAMES+1; end=min(count,page*PAGE_FRAMES)
        sheets={}
        for view in VIEWS:
            row_h=HEIGHT[view]+39; pair_w=WIDTH*2+GAP
            im=Image.new('RGB',(pair_w*2+54,row_h*6+79),(250,248,252));d=ImageDraw.Draw(im)
            d.text((14,9),f'{cid} · {TITLES[view]} · {page}/{total} · 左原版 / 右校色',font=font(23),fill=(45,32,65))
            d.text((14,43),'仅审阅裁切；交付序列保留原画布、动作、透明度与尺寸。',font=font(17),fill=(90,70,105))
            sheets[view]=(im,d,row_h)
        for slot,n in enumerate(range(start,end+1)):
            name=f'frame_{n:06d}.png'; sp,npng=src/name,new/name
            with Image.open(sp) as aa,Image.open(npng) as bb:
                if aa.mode!='RGBA' or bb.mode!='RGBA' or aa.size!=bb.size: raise ValueError('RGBA canvas mismatch')
                old,revised=aa.copy(),bb.copy()
            if old.getchannel('A').tobytes()!=revised.getchannel('A').tobytes(): raise ValueError('Alpha mismatch')
            rec=meta['frames'][n-1]
            if sha(sp)!=rec['source_rgba_sha256'] or sha(npng)!=rec['output_rgba_sha256']: raise ValueError('PNG binding mismatch')
            crops=boxes(target,cid,n,old,crop,approved)
            report['frames'].append({'frame':n,'time_sec':rec['time_sec'],'page':page,'crops':crops,
                'source_rgba_sha256':rec['source_rgba_sha256'],'output_rgba_sha256':rec['output_rgba_sha256'],
                'masks_sha256':rec['masks_sha256']})
            for view,(im,d,row_h) in sheets.items():
                x=14+(slot%2)*(WIDTH*2+GAP+26);y=77+(slot//2)*row_h
                d.text((x,y),f'#{n:06d} · {rec["time_sec"]:.3f}s · 原版 / 校色',font=font(18),fill=(45,32,65))
                for i,rgba in enumerate((old,revised)):
                    im.paste(panel(rgba,crops[view],HEIGHT[view]),(x+i*(WIDTH+GAP),y+30))
        for view,(im,_,__) in sheets.items():
            p=dest/view/f'page_{page:03d}.jpg';p.parent.mkdir(parents=True,exist_ok=True)
            im.save(p,quality=85,subsampling=0)
            report['pages'].append({'view':view,'page':page,'start_frame':start,'end_frame':end,
                'path':p.relative_to(target).as_posix(),'sha256':sha(p),'size':list(im.size)})
        print(f'{cid}: all four review views {start}-{end}/{count}',flush=True)
    if sha(mp)!=ms: raise ValueError('Clip metadata changed while rendering')
    write(manifest,report)


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--library',type=Path,default=Path('丽兹素材库')); ap.add_argument('--ids',nargs='+',required=True)
    ap.add_argument('--force',action='store_true');args=ap.parse_args();cv2.setNumThreads(2)
    for cid in args.ids: build(args.library.resolve(),cid,force=args.force)

if __name__=='__main__': main()
