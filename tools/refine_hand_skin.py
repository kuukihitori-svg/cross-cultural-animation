"""Propose original finger/hand RGB guards near inspected source glove instances.

Warm source components must touch the annotated glove neighbourhood; no knee,
face or garment is inferred globally. Candidate guards require actual review.
"""
from pathlib import Path
import argparse
import cv2
import numpy as np
from PIL import Image
from build_colour_library import read,write,sha
from colour_full_masks import _interpolated_polygons


def main():
    ap=argparse.ArgumentParser(description=__doc__);ap.add_argument('--library',type=Path,default=Path('丽兹素材库'))
    ap.add_argument('--id',required=True);ap.add_argument('--glove',required=True);ap.add_argument('--replace',required=True)
    args=ap.parse_args();cv2.setNumThreads(2);lib=args.library.resolve();target=lib/'统一校色/v1'
    path=target/'材质标注'/f'{args.id}.json';cfg=read(path);clip=cfg['clips'][args.id];region=clip['regions'][args.glove]
    meta=read(lib/'人物透明序列'/args.id/'metadata.json');tr=meta['transform'];s=tr['scale'];tx,ty=tr['translation']
    proposed={};records=[]
    for n in range(1,meta['frame_count']+1):
        if not any(a<=n<=b for a,b in region.get('active_ranges',[[1,meta['frame_count']]])):continue
        pts,*_=_interpolated_polygons(region,n);points=np.concatenate(pts)
        source=lib/'.cache/frames'/args.id/f'frame_{n:06d}.png';rgb=np.asarray(Image.open(source).convert('RGB'));h,w=rgb.shape[:2]
        x0,y0=np.maximum(np.floor(points.min(0)-35).astype(int),0);x1,y1=np.minimum(np.ceil(points.max(0)+35).astype(int),[w,h])
        pic=rgb[y0:y1,x0:x1];r,g,b=np.moveaxis(pic.astype(np.float32),-1,0)
        glove=np.zeros(pic.shape[:2],np.uint8);cv2.fillPoly(glove,[np.rint(p-[x0,y0]).astype(np.int32) for p in pts],1)
        neighbourhood=cv2.dilate(glove,np.ones((19,19),np.uint8))
        a=np.asarray(Image.open(lib/'人物透明序列'/args.id/f'frame_{n:06d}.png').getchannel('A'))
        yy,xx=np.indices(pic.shape[:2],np.float32)
        fg=cv2.remap(a,((xx+int(x0))*s+tx).astype(np.float32),((yy+int(y0))*s+ty).astype(np.float32),cv2.INTER_LINEAR)>8
        warm=((r-b>9)&(r-g>8)&(pic.max(-1)>65)&fg).astype(np.uint8)
        warm=cv2.morphologyEx(warm,cv2.MORPH_CLOSE,np.ones((3,3),np.uint8))
        nc,ll,stats,_=cv2.connectedComponentsWithStats(warm,8);polys=[]
        for i in range(1,nc):
            component=(ll==i)
            if stats[i,4]<4 or not np.any(component&(neighbourhood>0)):continue
            ys,xs=np.nonzero(component)
            polygon=cv2.convexHull(np.column_stack((xs+x0,ys+y0)).astype(np.float32)).reshape(-1,2)
            if len(polygon)>=3:polys.append(polygon.tolist())
        if polys:
            proposed[f'actual_{args.replace}_{n:06d}']={'material':'protected_skin','flow_strength':0,'margin_source_px':.6,
                'active_ranges':[[n,n]],'keyframes':{str(n):polys},
                'contour_source':'Source warm components touching inspected glove instance; original RGB guard candidate, pending actual finger review.'}
        records.append({'frame':n,'source_frame_sha256':sha(source),'component_count':len(polys)})
    refs=clip.setdefault('hand_skin_reference_regions',{})
    if args.replace in clip['regions']:refs.setdefault(args.replace,clip['regions'].pop(args.replace))
    for name in list(clip['regions']):
        if name.startswith(f'actual_{args.replace}_'):del clip['regions'][name]
    clip['regions'].update(proposed)
    clip.setdefault('hand_skin_proposals',{})[args.replace]={'tool_sha256':sha(__file__),'frames':records,
        'status':'pending_actual_review','glove_reference':args.glove}
    write(path,cfg);print(args.id,args.replace,'source candidates',len(proposed),flush=True)


if __name__=='__main__':main()
