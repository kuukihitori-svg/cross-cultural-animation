"""Export the three deterministic crease-preserving, continuous-boundary pilots.

Read-only inputs are main, v1 and v2. New RGB is graded from v1; the review
video compares v2 to v3. Geometry, source timing and alpha are never changed.
"""
from __future__ import annotations
import argparse, hashlib, json
from datetime import datetime, timezone
from pathlib import Path
import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont
from grade_colour_samples import comparison, union_crop, encode_comparison, LABEL_COLOURS
from grade_white_skirt_samples import gold
from matte_characters import make_alpha_webm
from skirt_fold_colour_v3 import whiten_fold_layers
from skirt_temporal_v3 import build_temporal_masks

def sha(path): return hashlib.sha256(Path(path).read_bytes()).hexdigest()
def read(path): return json.loads(Path(path).read_text(encoding='utf-8-sig'))
def write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')

def compare(before, after, crop, cid, n, time):
    view=comparison(before,after,crop,cid,n,time)
    d=ImageDraw.Draw(view); d.rectangle((0,0,1023,39),fill=(248,249,252))
    font=ImageFont.truetype('C:/Windows/Fonts/msyh.ttc',19)
    d.text((16,8),'v2 白裙',font=font,fill=(48,39,63))
    d.text((525,8),'v3 连续边界与褶皱',font=font,fill=(48,39,63))
    d.text((795,8),f'{cid} #{n:03d}',font=font,fill=(70,55,86))
    return view

def process(library, cid, draft_only=False):
    sample=library/'校色样片/v3'; previous=library/'校色样片/v1'
    baseline=library/'校色样片/v2'; main=library/'人物透明序列'/cid
    pdir=previous/'人物透明序列'/cid; bdir=baseline/'人物透明序列'/cid
    source=next(c for c in read(library/'索引/manifest.json')['clips'] if c['id']==cid)
    oldclip=next(c for c in read(baseline/'样片索引.json')['clips'] if c['id']==cid)
    bmeta,pmeta=read(main/'metadata.json'),read(pdir/'metadata.json')
    oldmeta=read(bdir/'metadata.json'); crop=union_crop(bmeta)
    engines={name:Path(__file__).with_name(name) for name in ('skirt_temporal_v3.py','skirt_fold_colour_v3.py')}
    engine_hashes={name:sha(path) for name,path in engines.items()}
    cfg=sample/'裙子蒙版配置.json'; config_sha=sha(cfg)
    masks=build_temporal_masks(library,cid,sample/'.cache/masks'/cid,flow_scale=1.,progress=lambda s:print(s,flush=True))
    assert len(masks)==121
    rows=[]; out=sample/'人物透明序列'/cid
    previews=sample/('.cache/draft_previews' if draft_only else '预览')
    previews.mkdir(parents=True,exist_ok=True)
    for f,row in zip(source['frames'],masks):
        n=f['frame']; assert row['frame']==n
        if draft_only and n not in (1,30,31,45,60,61,90,91,105,106,121): continue
        name=f'frame_{n:06d}.png'; a=np.array(Image.open(pdir/name).convert('RGBA'))
        x0,y0,x1,y1=row['roi_xyxy']; sl=np.s_[y0:y1,x0:x1]
        eligible=np.clip(np.asarray(row['skirt'],np.float32),0,1)
        coat=np.asarray(row['protected_jacket'])>.5
        extra=np.asarray(row['extra_protection'])>.02
        eligible[coat|extra|(a[sl][...,3]==0)]=0
        eligibility=np.rint(eligible*255).astype(np.uint8)
        eligible=eligibility.astype(np.float32)/255
        inner=np.minimum(np.asarray(row['inner'],np.float32),eligible)
        rgb,stats,ridge,erased=whiten_fold_layers(a[sl][...,:3],a[sl][...,3],eligible,inner,
            oldmeta['tone_source_L_range'],decoration_support=row.get('decoration_support'))
        result=a.copy(); result[sl][...,:3]=rgb
        edited=np.any(result[...,:3]!=a[...,:3],axis=-1)
        full_eligible=np.zeros(a.shape[:2],np.uint8); full_eligible[sl]=eligibility
        full_coat=np.zeros(a.shape[:2],np.uint8); full_coat[sl]=coat.astype(np.uint8)*255
        assert not np.any(edited&(full_eligible==0))
        assert not np.any(edited&(full_coat>0))
        assert np.array_equal(result[...,3],a[...,3])
        assert not np.any(edited&(a[...,3]==0))
        previous_view=Image.open(bdir/name).convert('RGBA')
        view=compare(previous_view,Image.fromarray(result),crop,cid,n,f['time_sec'])
        if draft_only or n in (1,30,31,45,57,60,61,90,91,105,106,121):
            view.save(previews/f'{cid}_{n:06d}_对照.jpg',quality=95,subsampling=0)
        if draft_only:
            print(cid,n,'draft folds',stats['ridge_pixels_gt_5'],flush=True); continue
        out.mkdir(parents=True,exist_ok=True); Image.fromarray(result).save(out/name,compress_level=6)
        for directory,arr in [('裙子蒙版',full_eligible),('上衣保护蒙版',full_coat)]:
            dest=sample/directory/cid; dest.mkdir(parents=True,exist_ok=True)
            Image.fromarray(arr).save(dest/name,compress_level=9)
        original=np.array(Image.open(main/name).convert('RGBA'))
        changed=np.any(original[...,:3]!=result[...,:3],axis=-1)
        labels=np.array(Image.open(previous/'应用蒙版'/cid/name)); labels[edited]=5;labels[~changed]=0
        label_im=Image.fromarray(labels).convert('P'); palette=[v for col in LABEL_COLOURS for v in col]
        label_im.putpalette(palette+[0]*(768-len(palette)))
        dest=sample/'应用蒙版'/cid;dest.mkdir(parents=True,exist_ok=True)
        label_im.save(dest/name,compress_level=9,transparency=0)
        cache=sample/'.cache/comparison'/cid;cache.mkdir(parents=True,exist_ok=True)
        view.save(cache/name.replace('.png','.jpg'),quality=95,subsampling=0)
        source_gold=int((gold(a[sl][...,:3])&(eligibility>0)).sum())
        remaining_gold=int((gold(rgb)&(eligibility>0)).sum());assert remaining_gold==0
        diag=dict(row.get('diagnostic',{}),roi_xyxy=list(row['roi_xyxy']),tone_source_L_range=oldmeta['tone_source_L_range'])
        rows.append({'frame':n,'time_sec':f['time_sec'],'source_rgba_sha256':sha(main/name),
            'previous_sample_rgba_sha256':sha(pdir/name),'comparison_baseline_rgba_sha256':sha(bdir/name),
            'sample_rgba_sha256':sha(out/name),'alpha_sha256':hashlib.sha256(a[...,3].tobytes()).hexdigest(),
            'alpha_pixel_identical':True,'changed_rgb_pixels':int(changed.sum()),
            'skirt_mask_sha256':sha(sample/'裙子蒙版'/cid/name),'applied_mask_sha256':sha(dest/name),
            'jacket_protection_sha256':sha(sample/'上衣保护蒙版'/cid/name),'jacket_rgb_pixel_identical':True,
            'skirt_edit_pixels':int(edited.sum()),'gold_stripe_source_pixels':source_gold,
            'remaining_gold_pixels_in_skirt':remaining_gold,'inpainted_decoration_pixels':int((erased>0).sum()),
            'non_skirt_rgb_pixel_identical':True,'transparent_rgb_unchanged':True,
            'fold_diagnostics':stats,'mask_diagnostics':diag})
        if n%30==0 or n==121:print(cid,n,'/121 v3 colour and folds exported',flush=True)
    if draft_only:return
    assert all(sha(path)==engine_hashes[name] for name,path in engines.items())
    assert sha(cfg)==config_sha
    runtime=dict(source,source_path=str((library/source['original_path']).resolve()))
    webm=sample/'视频'/f'{cid}_校色.webm'
    video_check=make_alpha_webm(sample,runtime,webm)
    mp4,compare_check=encode_comparison(sample,library,source)
    notes=['连续手绘衣摆与袖口边界，取消关键帧硬重置；裙内羽化保留原人物轮廓。',
        '白裙底色、淡紫阴影与真实褶皱暗线分层处理，去金纹时保护邻近竖褶。',
        '仅裙内RGB相对v1改变，逐帧透明度、画布、位置和动作保留；仍为待确认样片。',
        '视频与整身PNG对照：左v2、右v3；腰部近景：左v1实际衣料、右v3。']
    meta={'version':3,'operation':'continuous_skirt_boundary_and_fold_colour','clip_id':cid,
        'status':'sample_pending_user_confirmation','completed_at':datetime.now(timezone.utc).isoformat(),
        'base_export_completed_at':bmeta['completed_at'],'base_metadata_sha256':sha(main/'metadata.json'),
        'previous_sample_metadata_sha256':sha(pdir/'metadata.json'),
        'comparison_baseline_metadata_sha256':sha(bdir/'metadata.json'),
        'reference_sha256':sha(sample/'参考/原始四视图.png'),'palette_sha256':sha(sample/'参考/色彩锚点.json'),
        'mask_code_source_project_relative':'tools/skirt_temporal_v3.py',
        'mask_code_sha256':engine_hashes['skirt_temporal_v3.py'],
        'fold_colour_code_source_project_relative':'tools/skirt_fold_colour_v3.py',
        'fold_colour_code_sha256':engine_hashes['skirt_fold_colour_v3.py'],
        'mask_config_source':'裙子蒙版配置.json','mask_config_sha256':config_sha,
        'frame_count':121,'transform':bmeta['transform'],'comparison_fixed_crop_bbox':list(crop),
        'tone_source_L_range':oldmeta['tone_source_L_range'],'frames':rows,
        'alpha_pixel_identical_all_frames':True,'notes':notes,'applied_mask_labels':pmeta['applied_mask_labels'],
        'alpha_video_validation':video_check,'comparison_video_validation':compare_check,
        'review_status':'see_bound_full_frame_manual_review_record',
        'manual_review_record':f'审阅/人工复核_{cid[2:]}.json'}
    write(out/'metadata.json',meta)
    record={'id':cid,'short_name':oldclip['short_name'],'frame_count':121,'duration_sec':source['duration_sec'],
        'frames':[{'frame':f['frame'],'time_sec':f['time_sec']} for f in source['frames']],
        'rgba_directory':out.relative_to(sample).as_posix(),'alpha_video':webm.relative_to(sample).as_posix(),
        'comparison_video':mp4,'notes':notes,'review_status':meta['review_status'],
        'manual_review_record':meta['manual_review_record']}
    write(sample/'.cache/completed_clips'/f'{cid}.json',record)

def main():
    ap=argparse.ArgumentParser(description=__doc__);ap.add_argument('--library',type=Path,default=Path('丽兹素材库'))
    ap.add_argument('--ids',nargs='+',default=['LZ001','LZ009','LZ014'])
    ap.add_argument('--draft-only',action='store_true');args=ap.parse_args()
    cv2.setNumThreads(2)
    for cid in args.ids:process(args.library.resolve(),cid,args.draft_only)
if __name__=='__main__':main()
