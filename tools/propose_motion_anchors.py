"""Register explicitly chosen source poses to extra frames for manual review.

This annotates source geometry only. It does not alter RGB, alpha, scale, or
review status, and cannot establish a newly visible limb from an occluded one.
Each requested reference/target pair is an explicit operator choice.
"""
from pathlib import Path
import argparse
import copy
import cv2
import numpy as np
from PIL import Image
from build_colour_library import read, write, sha
from skirt_temporal_v3 import _flow_pair


def propose(library, cid, pairs):
    target=library/'统一校色/v1'
    path=target/'材质标注'/f'{cid}.json'
    cfg=read(path); clip=cfg['clips'][cid]; original=copy.deepcopy(clip['regions'])
    meta=read(library/'人物透明序列'/cid/'metadata.json');tr=meta['transform']
    s=float(tr['scale']);shift=np.asarray(tr['translation'],np.float32)
    box=tr['union_bbox'];lo=np.floor(np.asarray(box[:2])*s+shift-20).astype(int)
    hi=np.ceil(np.asarray(box[2:])*s+shift+20).astype(int)
    lo=np.maximum(lo,0);hi=np.minimum(hi,tr['canvas_size'])
    x0,y0=lo;x1,y1=hi
    offset=(shift-lo).astype(np.float32)
    cache={};bindings=[]
    def picture(n):
        if n not in cache:
            p=library/'人物透明序列'/cid/f'frame_{n:06d}.png'
            a=np.asarray(Image.open(p).convert('RGBA'))[y0:y1,x0:x1].copy()
            cache[n]=(cv2.cvtColor(a[...,:3],cv2.COLOR_RGB2GRAY),a[...,3]/255.)
        return cache[n]
    for number, anchor in pairs:
        if not 1<=number<=meta['frame_count']:raise ValueError('Target outside source')
        sg,sa=picture(anchor);tg,ta=picture(number)
        flow=_flow_pair(sg,tg,sa,ta,.5)['forward']
        names=[]
        for name,region in original.items():
            if not any(a<=number<=b for a,b in region.get('active_ranges',[[1,meta['frame_count']]])):continue
            if str(anchor) not in region['keyframes']:continue
            if str(number) in region['keyframes']:continue
            polygons=[]
            for p in region['keyframes'][str(anchor)]:
                p=np.asarray(p,np.float32);q=p*s+offset
                fx=cv2.remap(flow[...,0],q[:,0,None],q[:,1,None],cv2.INTER_LINEAR,borderMode=cv2.BORDER_REPLICATE).ravel()
                fy=cv2.remap(flow[...,1],q[:,0,None],q[:,1,None],cv2.INTER_LINEAR,borderMode=cv2.BORDER_REPLICATE).ravel()
                polygons.append((p+np.column_stack((fx,fy))/s).round(4).tolist())
            clip['regions'][name]['keyframes'][str(number)]=polygons;names.append(name)
            if name in clip.get('manual_region_overrides',{}):
                clip['manual_region_overrides'][name]['keyframes'][str(number)]=polygons
        bindings.append({'target_frame':number,'reference_frame':anchor,
            'reference_original_rgba_sha256':sha(library/'人物透明序列'/cid/f'frame_{anchor:06d}.png'),
            'target_original_rgba_sha256':sha(library/'人物透明序列'/cid/f'frame_{number:06d}.png'),
            'regions':names,'status':'registered_geometry_candidates_require_source_and_result_inspection'})
        print(cid,number,'from source pose',anchor,'candidate regions',len(names),flush=True)
    clip['extra_motion_anchor_proposal']={'tool_sha256':sha(__file__),'pairs':bindings,
        'operator_chosen_references':True,'never_synthesizes_missing_anatomy':True}
    clip['geometry_status']='additional_motion_anchors_pending_actual_review'
    write(path,cfg)


if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--library',type=Path,default=Path('丽兹素材库'))
    ap.add_argument('--id',required=True)
    ap.add_argument('--pairs',nargs='+',required=True,help='target:reference, for example 16:31')
    args=ap.parse_args();cv2.setNumThreads(2)
    propose(args.library.resolve(),args.id,[tuple(map(int,p.split(':'))) for p in args.pairs])
