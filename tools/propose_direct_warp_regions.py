"""Propose dense directly registered material masks without vertex interpolation.

Only explicitly seeded source regions are registered to immutable source RGBA.
This changes annotation candidates, never source RGB or alpha. Visual review
is mandatory; occlusions and new material visibility need separate seeds.
"""
from pathlib import Path
import argparse
import cv2
import numpy as np
from PIL import Image
from build_colour_library import read,write,sha
from colour_full_masks import _flow_pair,_region_sdf,_warp,_roi


def main():
    ap=argparse.ArgumentParser(description=__doc__);ap.add_argument('--library',type=Path,default=Path('丽兹素材库'))
    ap.add_argument('--id',required=True);ap.add_argument('--regions',nargs='+',required=True)
    ap.add_argument('--frames',nargs='+',type=int);ap.add_argument('--max-anchor-gap',type=int,default=16)
    args=ap.parse_args();cv2.setNumThreads(2);lib=args.library.resolve();target=lib/'统一校色/v1'
    path=target/'材质标注'/f'{args.id}.json';cfg=read(path);clip=cfg['clips'][args.id]
    meta=read(lib/'人物透明序列'/args.id/'metadata.json');count=meta['frame_count']
    nums=args.frames or list(range(1,count+1));roi=_roi(meta,clip);x0,y0,x1,y1=roi;shape=(y1-y0,x1-x0)
    scale=meta['transform']['scale'];shift=np.asarray(meta['transform']['translation'],np.float32)-np.array([x0,y0],np.float32)
    refs=clip.setdefault('direct_warp_source_regions',{})
    for name in args.regions:
        if name not in refs:refs[name]=clip['regions'][name]
    anchors={int(n) for name in args.regions for n in refs[name]['keyframes']}
    pictures={}
    def picture(n):
        if n not in pictures:
            im=np.asarray(Image.open(lib/'人物透明序列'/args.id/f'frame_{n:06d}.png').convert('RGBA'))[y0:y1,x0:x1]
            pictures[n]=(im,cv2.cvtColor(im[:,:,:3],cv2.COLOR_RGB2GRAY))
        return pictures[n]
    proposed={};rec=[]
    for n in nums:
        rgba,gray=picture(n);flows={}
        for name in args.regions:
            region=refs[name]
            if not any(a<=n<=b for a,b in region.get('active_ranges',[[1,count]])):continue
            keys=sorted(map(int,region['keyframes']));anchor=min(keys,key=lambda k:abs(k-n))
            if abs(anchor-n)>args.max_anchor_gap:raise ValueError(f'{args.id} #{n}: {name} needs closer source seed')
            points=[np.asarray(p,np.float32)*scale+shift for p in region['keyframes'][str(anchor)]]
            sdf=_region_sdf(points,shape)
            if anchor!=n:
                if anchor not in flows:
                    source,sourcegray=picture(anchor)
                    flows[anchor]=_flow_pair(sourcegray,gray,source[:,:,3]/255.,rgba[:,:,3]/255.,.5)
                sdf=_warp(sdf,flows[anchor]['backward'])
            hard=((sdf>=0)&(rgba[:,:,3]>8)).astype(np.uint8)
            contours,_=cv2.findContours(hard,cv2.RETR_EXTERNAL,cv2.CHAIN_APPROX_SIMPLE)
            contours=[p for p in contours if cv2.contourArea(p)>6]
            if not contours:raise ValueError(f'{args.id} #{n}: no registered {name} candidate')
            # A per-frame instance removes all cross-pose vertex interpolation.
            polygons=[((p.reshape(-1,2).astype(np.float32)-shift)/scale).round(4).tolist() for p in contours]
            proposed[f'direct_warp_{name}_{n:06d}']={'material':region['material'],'flow_strength':0,
                'margin_source_px':float(region.get('margin_source_px',.5)),
                'active_ranges':[[n,n]],'keyframes':{str(n):polygons},
                'contour_source':'Nearest explicit original-source seed directly registered with source RGBA DIS; candidate pending actual frame inspection.'}
            rec.append({'frame':n,'region':name,'seed':anchor,'source_rgba_sha256':sha(lib/'人物透明序列'/args.id/f'frame_{n:06d}.png')})
        if n not in anchors:pictures.pop(n,None)
    for name in args.regions:
        leftover=[n for n in range(1,count+1) if n not in nums and any(a<=n<=b for a,b in refs[name].get('active_ranges',[[1,count]]))]
        if leftover:
            ranges=[]
            for n in leftover:
                if ranges and ranges[-1][1]==n-1:ranges[-1][1]=n
                else:ranges.append([n,n])
            clip['regions'][name]={**refs[name],'active_ranges':ranges}
        else:clip['regions'].pop(name,None)
        for key in list(clip['regions']):
            if key.startswith(f'direct_warp_{name}_'):del clip['regions'][key]
    clip['regions'].update(proposed)
    clip['direct_warp_proposal']={'tool_sha256':sha(__file__),'status':'pending_actual_review','frames':rec}
    write(path,cfg);print(args.id,'direct source warp candidates',len(proposed),flush=True)


if __name__=='__main__':main()
