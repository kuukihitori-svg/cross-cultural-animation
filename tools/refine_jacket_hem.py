"""Propose source-bound coat hem contours inside an already annotated coat.

Only a caller-selected lower source band is refined. Dark source ink/material
support excludes the bright skirt; full visual review remains required.
"""
from pathlib import Path
import argparse
import cv2
import numpy as np
from PIL import Image
from build_colour_library import read,write,sha
from colour_full_masks import _interpolated_polygons,_flow_pair


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--library',type=Path,default=Path('丽兹素材库'))
    ap.add_argument('--id',required=True);ap.add_argument('--band-top',type=int,required=True)
    ap.add_argument('--source-max-value',type=int,default=145)
    args=ap.parse_args();cv2.setNumThreads(2)
    library=args.library.resolve();target=library/'统一校色/v1'
    path=target/'材质标注'/f'{args.id}.json';cfg=read(path);clip=cfg['clips'][args.id]
    if 'jacket_hem_reference_region' not in clip:
        clip['jacket_hem_reference_region']=clip['regions']['jacket_body']
    original=clip['jacket_hem_reference_region']
    curves=clip.get('inspected_jacket_hem_curves')
    count=read(library/'人物透明序列'/args.id/'metadata.json')['frame_count']
    proposed={};records=[]
    for n in range(1,count+1):
        src=library/'.cache/frames'/args.id/f'frame_{n:06d}.png'
        rgb=np.asarray(Image.open(src).convert('RGB'));h,w=rgb.shape[:2]
        domain=clip.get('inspected_coat_domain_polygons')
        polys,*_=_interpolated_polygons({'keyframes':domain} if domain else original,n)
        mask=np.zeros((h,w),np.uint8)
        cv2.fillPoly(mask,[np.rint(p).astype(np.int32) for p in polys],1)
        if domain:mask[rgb.max(-1)>160]=0
        yy=np.arange(h)[:,None]
        mask[(yy>=args.band_top)&(rgb.max(-1)>args.source_max_value)]=0
        if curves:
            curve,*_=_interpolated_polygons({'keyframes':curves},n)
            line=curve[0][np.argsort(curve[0][:,0])]
            limit=np.interp(np.arange(w),line[:,0],line[:,1])
            mask[yy>limit[None,:]+.5]=0
        # Preserve the connected coat while filling small internal colour holes.
        contours,_=cv2.findContours(mask,cv2.RETR_EXTERNAL,cv2.CHAIN_APPROX_SIMPLE)
        contours=[p for p in contours if cv2.contourArea(p)>=30]
        if not contours:raise ValueError(f'{args.id} #{n}: no coat candidate')
        proposed[f'actual_jacket_hem_{n:06d}']={
            'material':'jacket','margin_source_px':0.1,'flow_strength':0,
            'active_ranges':[[n,n]],'keyframes':{str(n):[p.reshape(-1,2).tolist() for p in contours]},
            'contour_source':'Source-dark coat support in the inspected lower waist band, inside existing coat domain; pending actual whole/upper review.'}
        records.append({'frame':n,'source_frame_sha256':sha(src)})
    clip['regions'].pop('jacket_body',None)
    for k in list(clip['regions']):
        if k.startswith('actual_jacket_hem_'):del clip['regions'][k]
    clip['regions'].update(proposed)
    clip['jacket_hem_proposal']={'tool_sha256':sha(__file__),'band_top_source_y':args.band_top,
        'source_max_value':args.source_max_value,'frames':records,'status':'pending_actual_review'}
    write(path,cfg);print(args.id,'coat hem candidates:',count,flush=True)


if __name__=='__main__':main()
