#!/usr/bin/env python3
"""White-skirt revision of the three RGB pilots; preserve v1 outside the skirt."""
from __future__ import annotations
import argparse
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
import cv2
import numpy as np
from PIL import Image
from colour_reference_palette import PALETTE, srgb_to_lab, reference_target_lab
from grade_colour_samples import (comparison, union_crop, encode_comparison,
                                  lab_to_linear, linear_to_uint8, LABEL_COLOURS)
from matte_characters import make_alpha_webm
from skirt_region_masks import make_skirt_masks

def sha(p): return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def read(p): return json.loads(Path(p).read_text(encoding='utf-8-sig'))
def write(p,d):
    p.parent.mkdir(parents=True,exist_ok=True)
    p.write_text(json.dumps(d,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
def gold(rgb):
    h=cv2.cvtColor(rgb,cv2.COLOR_RGB2HSV)
    return (h[...,0]>=12)&(h[...,0]<=42)&(h[...,1]/255>.14)&(h[...,2]/255>.24)

def whiten(rgb,alpha,masks,diagnostic):
    x0,y0,x1,y1=diagnostic['roi_xyxy']
    src=rgb[y0:y1,x0:x1]
    weight=masks['skirt'][y0:y1,x0:x1].copy()
    protection=np.maximum.reduce([masks[k][y0:y1,x0:x1] for k in
        ('protected_skin','protected_jacket','protected_gloves','protected_boots')])
    weight[protection>.02]=0
    # Save exactly the eligibility used by RGB, not a bounding rectangle.
    weight[weight<.04]=0
    eligible=np.rint(weight*255).astype(np.uint8)
    region=eligible>0
    L=cv2.cvtColor(src.astype(np.float32)/255,cv2.COLOR_RGB2LAB)[...,0]
    yellow=gold(src)&region
    erase=cv2.dilate(yellow.astype(np.uint8),cv2.getStructuringElement(cv2.MORPH_ELLIPSE,(11,11)))
    erase &= region.astype(np.uint8)
    # Remove the decoration's luminance edges, rather than turn yellow V's gray.
    clean=cv2.inpaint(L.astype(np.float32),erase,7,cv2.INPAINT_NS) if erase.any() else L.copy()
    low=cv2.GaussianBlur(clean,(0,0),1.15)
    detail=np.clip(clean-low,-4,4)
    detail[erase>0]=0
    # Fixed per-clip percentile anchors prevent per-frame histogram flicker.
    lo,hi=diagnostic['tone_source_L_range']
    tone=np.clip((clean-lo)/max(hi-lo,1),0,1)
    outer_L=86.14+12.03*np.power(tone,.60)+.25*detail
    inner_L=67.25+22.20*np.power(tone,.70)+.25*detail
    inner=np.divide(masks['inner'][y0:y1,x0:x1],np.maximum(weight,1e-6))
    inner=np.clip(inner,0,1)
    target_L=outer_L*(1-inner)+inner_L*inner
    # Keep narrow fold strokes while whitening the broad blue cloth.
    gray=cv2.cvtColor(src,cv2.COLOR_RGB2GRAY)
    blackhat=cv2.morphologyEx(gray,cv2.MORPH_BLACKHAT,np.ones((5,5),np.uint8)).astype(np.float32)
    line=np.clip((blackhat-8)/32,0,1)*(1-np.clip((L-22)/30,0,1))
    line[erase>0]=0
    target_L=target_L*(1-.60*line)+np.maximum(L,30)*(.60*line)
    outer_ab=reference_target_lab('skirt',np.clip(target_L,86.14,98.17))
    inner_ab=reference_target_lab('inner_skirt',np.clip(target_L,67.25,89.45))
    ab=outer_ab*(1-inner[...,None])+inner_ab*inner[...,None]
    target=np.dstack((np.clip(target_L,0,99),ab))
    converted=linear_to_uint8(lab_to_linear(target))
    # Recolour all eligible decoration pixels completely; otherwise a feather
    # can retain a yellow edge. Cloth outer boundary still follows the alpha.
    blend=np.clip(weight/.22,0,1)
    blend[yellow]=1
    out=rgb.copy()
    roi=out[y0:y1,x0:x1]
    revised=np.rint(src*(1-blend[...,None])+converted*blend[...,None]).astype(np.uint8)
    roi[region]=revised[region]
    # Warm decoration remnants are not allowed in this revision.
    remnant=gold(roi)&region
    roi[remnant]=converted[remnant]
    full=np.zeros(alpha.shape,np.uint8);full[y0:y1,x0:x1]=eligible
    changed=np.any(out!=rgb,axis=-1)
    assert not np.any(changed&(full==0))
    assert not np.any(changed&(alpha==0))
    remaining=int((gold(roi)&region).sum())
    assert remaining==0,remaining
    return out,full,{'skirt_edit_pixels':int(changed.sum()),
        'gold_stripe_source_pixels':int(yellow.sum()),'remaining_gold_pixels_in_skirt':remaining,
        'inpainted_decoration_pixels':int((erase>0).sum()),
        'non_skirt_rgb_pixel_identical':True,'transparent_rgb_unchanged':True}

def tone_ranges(library,previous,cid):
    values=[]
    for n in (1,31,61,91,121):
        a=np.asarray(Image.open(previous/'人物透明序列'/cid/f'frame_{n:06d}.png').convert('RGBA'))
        masks,_,diag=make_skirt_masks(a[...,:3],a[...,3],cid,n)
        x0,y0,x1,y1=diag['roi_xyxy'];rgb=a[y0:y1,x0:x1,:3]
        L=cv2.cvtColor(rgb.astype(np.float32)/255,cv2.COLOR_RGB2LAB)[...,0]
        select=(masks['outer'][y0:y1,x0:x1]>.65)&~gold(rgb)
        values.append(L[select])
    return [float(v) for v in np.percentile(np.concatenate(values),(4,96))]

def process(library,sample,previous,clip,draft):
    cid=clip['id'];base=library/'人物透明序列'/cid
    prev=previous/'人物透明序列'/cid;out=sample/'人物透明序列'/cid
    bmeta=read(base/'metadata.json');pmeta=read(prev/'metadata.json')
    crop=union_crop(bmeta);ranges=tone_ranges(library,previous,cid)
    print(cid,'fixed source tone anchors',ranges,flush=True)
    code=Path(__file__).with_name('skirt_region_masks.py');csha=sha(code)
    cfg=sample/'裙子蒙版配置.json';fsha=sha(cfg)
    rows=[];state=None
    for f in clip['frames']:
        n=f['frame']
        if draft and n not in (1,31,61,91,121):continue
        name=f'frame_{n:06d}.png';a=np.asarray(Image.open(prev/name).convert('RGBA'))
        masks,state,diag=make_skirt_masks(a[...,:3],a[...,3],cid,n,state)
        diag['tone_source_L_range']=ranges
        rgb,elig,stats=whiten(a[...,:3],a[...,3],masks,diag)
        result=np.dstack((rgb,a[...,3]));im=Image.fromarray(result)
        src=Image.open(base/name).convert('RGBA')
        view=comparison(src,im,crop,cid,n,f['time_sec'])
        preview=sample/('.cache/draft_previews' if draft else '预览');preview.mkdir(parents=True,exist_ok=True)
        if draft or n in (1,31,45,57,61,91,106,121):view.save(preview/f'{cid}_{n:06d}_对照.jpg',quality=95,subsampling=0)
        if draft:
            print(cid,n,stats,flush=True);continue
        out.mkdir(parents=True,exist_ok=True);im.save(out/name,compress_level=6)
        sm=sample/'裙子蒙版'/cid;sm.mkdir(parents=True,exist_ok=True);Image.fromarray(elig).save(sm/name,compress_level=9)
        coat=(masks['protected_jacket']>.02).astype(np.uint8)*255
        cp=sample/'上衣保护蒙版'/cid;cp.mkdir(parents=True,exist_ok=True);Image.fromarray(coat).save(cp/name,compress_level=9)
        assert not np.any(np.any(a[...,:3]!=rgb,axis=-1)&(coat>0)), 'Coat RGB changed'
        original=np.asarray(src);changed=np.any(original[...,:3]!=rgb,axis=-1)
        labels=np.asarray(Image.open(previous/'应用蒙版'/cid/name)).copy()
        labels[np.any(a[...,:3]!=rgb,axis=-1)]=5;labels[~changed]=0
        label_im=Image.fromarray(labels).convert('P');pal=[c for col in LABEL_COLOURS for c in col]
        label_im.putpalette(pal+[0]*(768-len(pal)))
        md=sample/'应用蒙版'/cid;md.mkdir(parents=True,exist_ok=True);label_im.save(md/name,compress_level=9,transparency=0)
        cache=sample/'.cache/comparison'/cid;cache.mkdir(parents=True,exist_ok=True);view.save(cache/name.replace('.png','.jpg'),quality=95,subsampling=0)
        rows.append({'frame':n,'time_sec':f['time_sec'],'source_rgba_sha256':sha(base/name),
            'previous_sample_rgba_sha256':sha(prev/name),'sample_rgba_sha256':sha(out/name),
            'alpha_sha256':hashlib.sha256(a[...,3].tobytes()).hexdigest(),'alpha_pixel_identical':True,
            'changed_rgb_pixels':int(changed.sum()),'skirt_mask_sha256':sha(sm/name),
            'applied_mask_sha256':sha(md/name),**stats,'mask_diagnostics':diag})
        rows[-1].update(jacket_rgb_pixel_identical=True,jacket_protection_sha256=sha(cp/name))
        if n%30==0 or n==121:print(cid,n,'/121 white skirt, no yellow stripes',flush=True)
    if draft:return None
    assert sha(code)==csha and sha(cfg)==fsha,'Masks changed during export'
    runtime=dict(clip,source_path=str((library/clip['original_path']).resolve()))
    webm=sample/'视频'/f'{cid}_校色.webm'
    avcheck=make_alpha_webm(sample,runtime,webm)
    mp4,mpcheck=encode_comparison(sample,library,clip)
    notes=['白裙修正版：裙面按四视图白色、淡紫阴影及内衬校正；裙内金纹颜色和亮度边缘已去除。',
        '仅裙子局部RGB相对v1改变；裙外RGB、逐帧alpha、固定画布和动作均保持。',
        '裙面明度按用户要求提升，保留褶皱的相对明暗；原裙型和褶皱几何仍保留。']
    meta={'version':2,'operation':'white_skirt_revision','clip_id':cid,'status':'sample_pending_user_confirmation',
        'completed_at':datetime.now(timezone.utc).isoformat(),'base_export_completed_at':bmeta['completed_at'],
        'base_metadata_sha256':sha(base/'metadata.json'),'previous_sample_metadata_sha256':sha(prev/'metadata.json'),
        'reference_sha256':sha(sample/'参考/原始四视图.png'),'palette_sha256':sha(sample/'参考/色彩锚点.json'),
        'mask_code_source_project_relative':'tools/skirt_region_masks.py','mask_code_sha256':csha,
        'mask_config_source':'裙子蒙版配置.json','mask_config_sha256':fsha,'frame_count':121,'transform':bmeta['transform'],
        'comparison_fixed_crop_bbox':list(crop),'tone_source_L_range':ranges,'frames':rows,
        'alpha_pixel_identical_all_frames':True,'notes':notes,
        'applied_mask_labels':pmeta['applied_mask_labels'],'alpha_video_validation':avcheck,
        'comparison_video_validation':mpcheck,'review_status':'see_bound_full_frame_manual_review_record',
        'manual_review_record':f'审阅/人工复核_{cid[2:]}.json'}
    write(out/'metadata.json',meta)
    return {'id':cid,'short_name':clip['short_name'],'frame_count':121,'duration_sec':clip['duration_sec'],
        'frames':[{'frame':f['frame'],'time_sec':f['time_sec']} for f in clip['frames']],
        'rgba_directory':out.relative_to(sample).as_posix(),'alpha_video':webm.relative_to(sample).as_posix(),
        'comparison_video':mp4,'notes':notes,'review_status':meta['review_status'],
        'manual_review_record':meta['manual_review_record']}

def main():
    ap=argparse.ArgumentParser();ap.add_argument('--library',default='丽兹素材库');ap.add_argument('--ids',nargs='+',default=['LZ001','LZ009','LZ014']);ap.add_argument('--draft-only',action='store_true');ap.add_argument('--no-index',action='store_true');args=ap.parse_args()
    cv2.setNumThreads(2);library=Path(args.library).resolve();previous=library/'校色样片/v1';sample=library/'校色样片/v2'
    names={c['id']:c['short_name'] for c in read(previous/'样片索引.json')['clips']}
    records=[]
    for c in read(library/'索引/manifest.json')['clips']:
        if c['id'] in args.ids:
            r=process(library,sample,previous,dict(c,short_name=names[c['id']]),args.draft_only)
            if r:
                records.append(r);write(sample/'.cache/completed_clips'/f'{c["id"]}.json',r)
    if not args.draft_only and not args.no_index:write(sample/'样片索引.json',{'version':2,'status':'sample_pending_user_confirmation','reference':'参考/原始四视图.png','clips':records})
if __name__=='__main__':main()
