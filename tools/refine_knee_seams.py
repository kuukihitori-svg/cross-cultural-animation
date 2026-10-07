"""Propose source skin-edge guards inside manually established leg openings.

The traced opening remains the semantic guide. Source colour only recovers
missed lateral/lower skin and antialias pixels near it. The small local search
cannot mark the entire skirt as skin; every resulting frame needs review.
"""
from pathlib import Path
import argparse
import copy
import cv2
import numpy as np
from PIL import Image
from colour_full_masks import _interpolated_polygons
from build_colour_library import read,write,sha


def refine(library,cid,numbers):
    target=library/'统一校色/v1';path=target/'材质标注'/f'{cid}.json'
    cfg=read(path);clip=cfg['clips'][cid]
    source=library/'人物透明序列'/cid;meta=read(source/'metadata.json')
    if 'skin_seam_reference_regions' not in clip:
        clip['skin_seam_reference_regions']={k:copy.deepcopy(clip['regions'][k]) for k in ('right_knee','left_knee')}
    guides=clip['skin_seam_reference_regions'];tr=meta['transform'];s=tr['scale'];tx,ty=tr['translation']
    records=[];regions={}
    for n in numbers:
        rawpath=library/'.cache/frames'/cid/f'frame_{n:06d}.png'
        rgb=np.asarray(Image.open(rawpath).convert('RGB'));h,w=rgb.shape[:2]
        a=np.asarray(Image.open(source/f'frame_{n:06d}.png').getchannel('A'))
        yy,xx=np.indices((h,w),np.float32)
        fg=cv2.remap(a,xx*s+tx,yy*s+ty,cv2.INTER_LINEAR)>8
        guide=np.zeros((h,w),np.uint8)
        for reg in guides.values():
            p,*_=_interpolated_polygons(reg,n)
            cv2.fillPoly(guide,[np.rint(q).astype(np.int32) for q in p],1)
        # Extend sideways and downward only. Never move the traced top seam
        # upward into a warm stripe on the fabric above the opening.
        envelope=cv2.dilate(guide,np.ones((1,25),np.uint8))
        for dy in range(1,8):envelope[dy:] |= guide[:-dy]
        r,g,b=np.moveaxis(rgb.astype(np.float32),-1,0)
        selected=((r-b>9)&(r-g>8)&(rgb.max(-1)>65)&fg&(envelope>0)).astype(np.uint8)
        selected=cv2.morphologyEx(selected,cv2.MORPH_CLOSE,np.ones((3,3),np.uint8))
        selected &= envelope
        nc,ll,st,_=cv2.connectedComponentsWithStats(selected,8)
        contours=[]
        for label in range(1,nc):
            if st[label,cv2.CC_STAT_AREA]<24:continue
            cs,_=cv2.findContours((ll==label).astype(np.uint8),cv2.RETR_EXTERNAL,cv2.CHAIN_APPROX_SIMPLE)
            for c in cs:
                q=c.reshape(-1,2)
                if len(q)>=3:contours.append(q.tolist())
        if not contours:raise ValueError(f'{cid} #{n}: no actual skin in established source opening')
        regions[f'actual_leg_seam_{n:06d}']={'material':'protected_skin','margin_source_px':.9,'flow_strength':0,
            'active_ranges':[[n,n]],'keyframes':{str(n):contours},
            'contour_source':'Original source skin component constrained to traced lower-leg opening; per-frame proposal requires RGB inspection.'}
        records.append({'frame':n,'original_source_frame_sha256':sha(rawpath),
            'protected_source_pixels':int(selected.sum()),'region_count':len(contours)})
    for name in list(clip['regions']):
        if name in ('right_knee','left_knee') or name.startswith('actual_leg_seam_'):del clip['regions'][name]
    clip['regions'].update(regions)
    clip['skin_seam_proposal']={'tool_sha256':sha(__file__),'frames':records,
        'top_seam_not_expanded_upward':True,'status':'source_constrained_candidates_pending_actual_review'}
    clip['geometry_status']='source_constrained_skin_seams_pending_actual_review'
    write(path,cfg);print(cid,'source leg edges proposed:',len(numbers),flush=True)


if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--library',type=Path,default=Path('丽兹素材库'));ap.add_argument('--ids',nargs='+',required=True)
    ap.add_argument('--frames',nargs='+',type=int);args=ap.parse_args();cv2.setNumThreads(2)
    for cid in args.ids:
        count=read(args.library/'人物透明序列'/cid/'metadata.json')['frame_count']
        refine(args.library.resolve(),cid,args.frames or list(range(1,count+1)))
