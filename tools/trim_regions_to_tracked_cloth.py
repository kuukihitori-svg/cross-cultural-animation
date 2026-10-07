"""Propose source geometry trims where inspected cloth contradicts old guards.

Writes an ignored candidate recipe only. This is geometry editing; neither the
frozen RGB engine nor delivery/original PNGs are changed. Trims still require
actual source and corrected-frame review, especially near ambiguous occlusions.
"""
from pathlib import Path
import argparse
import copy
import cv2
import numpy as np
from PIL import Image
from build_colour_library import read, write, sha
from colour_full_masks import _active, _interpolated_polygons, _validate
from import_sam2_regions import split_binary


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--library',type=Path,default=Path('丽兹素材库'))
    ap.add_argument('--id',required=True);ap.add_argument('--recipe',type=Path,required=True)
    ap.add_argument('--tracking',type=Path,required=True);ap.add_argument('--cloth-object',type=int,required=True)
    ap.add_argument('--regions',nargs='+',required=True);ap.add_argument('--name',default='cloth_trim')
    args=ap.parse_args();cv2.setNumThreads(2);lib=args.library.resolve();cfg=copy.deepcopy(read(args.recipe))
    clip=cfg['clips'][args.id];track=args.tracking.resolve();manifest=read(track/'manifest.json')
    if manifest['clip_id']!=args.id or manifest['status']!='candidate_masks_only_pending_actual_inspection':
        raise ValueError('Finished candidate manifest required')
    count=read(lib/'人物透明序列'/args.id/'metadata.json')['frame_count'];lo,hi=manifest['original_frame_range']
    first=min(x['frame'] for x in manifest['seed_bindings']);candidates={(x['direction'],x['frame'],int(x['object_id'])):x for x in manifest['candidates']}
    refs={name:clip['regions'].pop(name) for name in args.regions};records=[]
    for name,region in refs.items():
        if region['material'].startswith('skirt'):
            raise ValueError('Do not trim true skirt into non-skirt')
        retained=[]
        for a,b in region.get('active_ranges',[[1,count]]):
            if a<lo:retained.append([a,min(b,lo-1)])
            if b>hi:retained.append([max(a,hi+1),b])
        if retained:
            old=copy.deepcopy(region);old['active_ranges']=retained;clip['regions'][name+'_outside_cloth_trim']=old
        for n in range(lo,hi+1):
            if not _active(region,n,count):continue
            direction='forward' if n>=first else 'backward';item=candidates[(direction,n,args.cloth_object)];path=lib/item['path']
            if sha(path)!=item['sha256']:raise ValueError('Tracking mask hash changed')
            cloth=np.asarray(Image.open(path).convert('L'))>127
            points,*_=_interpolated_polygons(region,n);support=np.zeros(cloth.shape,np.uint8)
            cv2.fillPoly(support,[np.rint(p).astype(np.int32) for p in points],1)
            margin=float(region.get('margin_source_px',.8));radius=int(np.ceil(margin))
            if radius:support=cv2.dilate(support,np.ones((radius*2+1,radius*2+1),np.uint8))
            trimmed=(support>0)&~cloth;outer,holes,error=split_binary(trimmed)
            # Importing holes as another material would suppress genuine cloth
            # for this trim. Split a holed support into filled row runs instead,
            # so every polygon remains part of this specific material only.
            if holes:
                outer=[]
                for y in range(trimmed.shape[0]):
                    xs=np.flatnonzero(trimmed[y]);starts=xs[np.r_[True,np.diff(xs)>1]] if len(xs) else []
                    ends=xs[np.r_[np.diff(xs)>1,True]] if len(xs) else []
                    for x0,x1 in zip(starts,ends):
                        outer.append([[int(x0),y],[int(x1)+.45,y],[int(x1)+.45,y+.45],[int(x0),y+.45]])
                error=0
            if outer:
                fresh={k:copy.deepcopy(v) for k,v in region.items() if k not in ['keyframes','active_ranges','flow_strength','margin_source_px']}
                fresh.update(flow_strength=0,margin_source_px=0,active_ranges=[[n,n]],keyframes={str(n):outer},
                    contour_source='Old source support trimmed against inspected true-cloth tracking candidate; actual RGB review pending.')
                clip['regions'][f'{args.name}_{name}_{n:06d}']=fresh
            records.append({'region':name,'frame':n,'old_support_pixels':int(support.sum()),'retained_pixels':int(trimmed.sum()),
                'removed_true_cloth_candidate_pixels':int(np.count_nonzero((support>0)&cloth)),
                'candidate_cloth_sha256':item['sha256'],'reconstruction_difference_pixels':error})
    clip.setdefault('cloth_trim_reference_regions',{})[args.name]=refs
    clip.setdefault('cloth_trim_candidates',{})[args.name]={'status':'pending_actual_source_and_RGB_review','recipe_sha256':sha(args.recipe),
        'tracking_manifest_sha256':sha(track/'manifest.json'),'tool_sha256':sha(__file__),'frames':records}
    clip['geometry_status']='cloth_trim_candidates_pending_actual_review';_validate(cfg,clip,count)
    out=lib/'.cache/sam2-local/config_candidates'/args.id/(args.name+'.json');write(out,cfg)
    print(out,'candidate only; trimmed true-cloth pixels',sum(x['removed_true_cloth_candidate_pixels'] for x in records),flush=True)


if __name__=='__main__':main()
