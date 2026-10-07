"""Recover original face RGB inside an established source-head search area.

No face is redrawn. Largest source skin support in the annotated head area is
filled across the eyes/mouth, with nearby ears retained. The result is a
per-frame protection proposal and requires inspection before delivery.
"""
from pathlib import Path
import argparse
import cv2
import numpy as np
from PIL import Image
from colour_full_masks import _interpolated_polygons
from build_colour_library import read,write,sha


def refine(library,cid,numbers):
    target=library/'统一校色/v1';path=target/'材质标注'/f'{cid}.json'
    cfg=read(path);clip=cfg['clips'][cid];meta=read(library/'人物透明序列'/cid/'metadata.json')
    tr=meta['transform'];s=tr['scale'];tx,ty=tr['translation'];regions={};records=[]
    for n in numbers:
        head,*_=_interpolated_polygons(clip['regions']['crown'],n);points=np.concatenate(head)
        rawpath=library/'.cache/frames'/cid/f'frame_{n:06d}.png'
        rgb=np.asarray(Image.open(rawpath).convert('RGB'));h,w=rgb.shape[:2]
        x0,y0=np.maximum(np.floor(points.min(0)-[45,5]).astype(int),0)
        x1,y1=np.minimum(np.ceil(points.max(0)+[45,60]).astype(int),[w,h])
        pic=rgb[y0:y1,x0:x1];r,g,b=np.moveaxis(pic.astype(np.float32),-1,0)
        a=np.asarray(Image.open(library/'人物透明序列'/cid/f'frame_{n:06d}.png').getchannel('A'))
        yy,xx=np.indices(pic.shape[:2],np.float32)
        fg=cv2.remap(a,((xx+int(x0))*s+tx).astype(np.float32),((yy+int(y0))*s+ty).astype(np.float32),cv2.INTER_LINEAR)>8
        warm=((r-b>7)&(r-g>5)&(pic.max(-1)>105)&fg).astype(np.uint8)
        warm=cv2.morphologyEx(warm,cv2.MORPH_CLOSE,np.ones((3,3),np.uint8))
        nc,ll,st,cc=cv2.connectedComponentsWithStats(warm,8)
        choices=[i for i in range(1,nc) if st[i,4]>=100]
        if not choices:raise ValueError(f'{cid} #{n}: no source face candidate; manual correction required')
        main=max(choices,key=lambda i:st[i,4]);mask=(ll==main).astype(np.uint8)
        near=cv2.dilate(mask,np.ones((19,19),np.uint8))
        for i in range(1,nc):
            if i!=main and st[i,4]>=8 and np.any((ll==i)&(near>0)):mask[ll==i]=1
        ys,xs=np.nonzero(mask);poly=cv2.convexHull(np.column_stack((xs+x0,ys+y0)).astype(np.float32)).reshape(-1,2)
        regions[f'actual_face_guard_{n:06d}']={'material':'protected_face','margin_source_px':1.,'flow_strength':0,
            'active_ranges':[[n,n]],'keyframes':{str(n):[poly.tolist()]},
            'contour_source':'Original-source main face and nearby ears in established head search envelope; filled eye/mouth support, pending actual RGB review.'}
        records.append({'frame':n,'original_source_frame_sha256':sha(rawpath),
            'source_search_bbox':[int(x0),int(y0),int(x1),int(y1)],'face_support_bbox':np.r_[poly.min(0),poly.max(0)].tolist()})
    if 'face' in clip['regions']:clip.setdefault('face_guard_reference_region',clip['regions']['face'])
    for name in list(clip['regions']):
        if name=='face' or name.startswith('actual_face_guard_'):del clip['regions'][name]
    clip['regions'].update(regions)
    clip['face_guard_proposal']={'tool_sha256':sha(__file__),'frames':records,
        'status':'original_source_face_guards_pending_actual_review'}
    write(path,cfg);print(cid,'source face guards proposed:',len(numbers),flush=True)


if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__);ap.add_argument('--library',type=Path,default=Path('丽兹素材库'))
    ap.add_argument('--ids',nargs='+',required=True);ap.add_argument('--frames',nargs='+',type=int)
    args=ap.parse_args();cv2.setNumThreads(2)
    for cid in args.ids:
        count=read(args.library/'人物透明序列'/cid/'metadata.json')['frame_count']
        refine(args.library.resolve(),cid,args.frames or list(range(1,count+1)))
