"""Locally correct published v3 eligibility using reviewed source boundaries.

No RGB, alpha or transforms are edited here. Each region has independent
source-coordinate keyframes. Direct image registration to the two bracketing
anchors refines its interpolated signed distance; there is no recursive mask.
Explicit non-skirt protection wins over every cloth inclusion.
"""
from __future__ import annotations
import hashlib
import json
from pathlib import Path
from typing import Callable
import cv2
import numpy as np
from PIL import Image
from skirt_temporal_v3 import _sdf, _step, _resample_polygon, _flow_pair, _warp, _key_pair


def _sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _polygon(region, number):
    keys = sorted(map(int, region['keyframes']))
    lo = max((k for k in keys if k <= number), default=keys[0])
    hi = min((k for k in keys if k >= number), default=keys[-1])
    a = np.asarray(region['keyframes'][str(lo)], np.float32)
    b = np.asarray(region['keyframes'][str(hi)], np.float32)
    if a.shape != b.shape:
        a, b = _resample_polygon(a), _resample_polygon(b)
    t = 0. if hi == lo else (number-lo)/(hi-lo)
    return a*(1-t)+b*t, lo, hi, t


def build_boundary_masks(library: Path, cid: str, cache: Path, *,
                         frame_numbers: list[int] | None = None,
                         progress: Callable[[str], None] | None = None):
    library, cache = Path(library), Path(cache)
    sample, baseline = library/'校色样片/v4', library/'校色样片/v3'
    cfg_path = sample/'局部边界矫正.json'
    config = json.loads(cfg_path.read_text(encoding='utf-8'))
    clip = config['clips'][cid]
    metadata_path = baseline/'人物透明序列'/cid/'metadata.json'
    meta = json.loads(metadata_path.read_text(encoding='utf-8'))
    assert _sha(metadata_path) == clip['baseline_metadata_sha256']
    roi = tuple(meta['frames'][0]['mask_diagnostics']['roi_xyxy'])
    x0,y0,x1,y1 = roi
    shape = y1-y0,x1-x0
    scale = float(meta['transform']['scale'])
    offset = np.asarray(meta['transform']['translation'],np.float32)-np.asarray(roi[:2],np.float32)
    numbers = frame_numbers or list(range(1,122))
    if numbers != sorted(set(numbers)):
        raise ValueError('Frame numbers must be unique and increasing')
    cache.mkdir(parents=True,exist_ok=True)
    pictures = {}
    flow_cache = {}
    def picture(n):
        if n not in pictures:
            p=library/'校色样片/v1/人物透明序列'/cid/f'frame_{n:06d}.png'
            rgba=np.asarray(Image.open(p).convert('RGBA'))[y0:y1,x0:x1]
            pictures[n]=(rgba,cv2.cvtColor(rgba[...,:3],cv2.COLOR_RGB2GRAY))
        return pictures[n]
    def distance(region,n):
        interpolated,lo,hi,t=_polygon(region,n)
        d=_sdf([interpolated*scale+offset],shape)
        strength=float(region.get('flow_strength',config.get('flow_strength',.80)))
        if lo==hi or strength==0:
            return d
        anchor_weight=float(region.get('manual_anchor_weight',.15))
        numerator=d*anchor_weight; denominator=np.full(shape,anchor_weight,np.float32)
        target,targetgray=picture(n)
        for anchor,timeweight in ((lo,1-t),(hi,t)):
            if timeweight<=0: continue
            key=(anchor,n)
            if key not in flow_cache:
                src,srcgray=picture(anchor)
                flow_cache[key]=_flow_pair(srcgray,targetgray,src[...,3]/255.,target[...,3]/255.,.5)
            pair=flow_cache[key]
            anchorpoly=np.asarray(region['keyframes'][str(anchor)],np.float32)
            registered=_warp(_sdf([anchorpoly*scale+offset],shape),pair['backward'])
            limit=float(region.get('flow_max_source_px',12.))*scale
            registered=d+np.clip(registered-d,-limit,limit)
            weight=strength*timeweight*pair['backward_confidence']
            numerator+=registered*weight; denominator+=weight
        return numerator/denominator
    geometry=json.loads((baseline/'裙子蒙版配置.json').read_text(encoding='utf-8'))['clips'][cid]
    result=[]
    for i,n in enumerate(numbers):
        flow_cache.clear()
        name=f'frame_{n:06d}.png'
        rgba,_=picture(n); alpha=rgba[...,3]
        oldrow=meta['frames'][n-1]
        skirtpath=baseline/'裙子蒙版'/cid/name
        coatpath=baseline/'上衣保护蒙版'/cid/name
        assert _sha(skirtpath)==oldrow['skirt_mask_sha256']
        assert _sha(coatpath)==oldrow['jacket_protection_sha256']
        old=np.asarray(Image.open(skirtpath))[y0:y1,x0:x1].astype(np.float32)/255.
        coat=(np.asarray(Image.open(coatpath))[y0:y1,x0:x1]>0)
        exclusion=np.zeros(shape,bool); inclusion=np.zeros(shape,np.float32)
        roles={}
        for role,region in clip['regions'].items():
            d=distance(region,n)
            margin=float(region.get('margin_source_px',.8))*scale
            if region['mode']=='exclude':
                support=d>=-margin
                if region.get('material_filter')=='bright_boot_piping':
                    colour=rgba[...,:3].astype(np.float32)/255.
                    value=colour.max(axis=-1)
                    saturation=(value-colour.min(axis=-1))/np.maximum(value,.001)
                    # Small reviewed boot-rim envelopes: preserve the bright
                    # neutral piping without protecting the peach knee or
                    # pale blue cloth behind it.
                    support&=(value>.76)&(saturation<.22)&(alpha>0)
                exclusion|=support
                roles[role]={'mode':'exclude','pixels':int(((old>0)&support).sum())}
            elif region['mode']=='include':
                weight=_step(-margin,max(.8,config.get('inward_feather_px',2.)),d)
                inclusion=np.maximum(inclusion,weight)
                roles[role]={'mode':'include','pixels':int(((old==0)&(weight>0)).sum())}
            else: raise ValueError(region['mode'])
        safe=(~coat)&(~exclusion)&(alpha>0)
        target=np.maximum(old,inclusion)*safe
        # Feather on the skirt side of newly protected material, never inside
        # a cuff, a knee or a boot. Keep v3 weights everywhere else.
        clearance=cv2.distanceTransform((~exclusion).astype(np.uint8),cv2.DIST_L2,5)
        target*= _step(0,float(config.get('inward_feather_px',2.)),clearance)
        extra=exclusion&(alpha>0)
        a,b,t=_key_pair(geometry,n)
        hem=(a['inner_start_source_y']*(1-t)+b['inner_start_source_y']*t)*scale+meta['transform']['translation'][1]-y0
        yy=np.arange(shape[0],dtype=np.float32)[:,None]
        rgb=rgba[...,:3].astype(np.float32)/255.
        inner=target*_step(hem-3,hem+7,yy)*_step(.012,.06,rgb[...,2]-rgb[...,1])*(1-_step(.62,.83,rgb.max(axis=-1)))
        protected=(coat|extra).astype(np.uint8)
        diag=dict(oldrow['mask_diagnostics'])
        diag.update(algorithm_version=4,baseline_version=3,roi_xyxy=list(roi),
            baseline_skirt_mask_sha256=_sha(skirtpath),baseline_jacket_protection_sha256=_sha(coatpath),
            source_annotation_coordinates=True,independent_region_keyframes=True,
            no_keyframe_reset=True,roles=roles,
            explicit_excluded_old_eligible_pixels=int(((old>0)&exclusion).sum()),
            added_support_pixels=int(((old==0)&(target>0)).sum()),
            removed_support_pixels=int(((old>0)&(target==0)).sum()),
            protected_nonskirt_pixels=int(protected.sum()),
            coat_skirt_overlap=int((coat&(target>0)).sum()),
            feather_policy='Inward from explicit non-skirt boundaries; published v3 eligibility elsewhere.')
        assert not ((target>0)&(protected>0)).any()
        path=cache/name.replace('.png','.npz')
        np.savez(path,skirt=target,inner=inner,protected_jacket=coat.astype(np.uint8),
            extra_protection=extra.astype(np.uint8),protected_nonskirt=protected,roi_xyxy=np.asarray(roi),frame=n)
        result.append(dict(frame=n,roi_xyxy=list(roi),skirt=target,inner=inner,
            protected_jacket=coat.astype(np.uint8),extra_protection=extra.astype(np.uint8),
            protected_nonskirt=protected,diagnostic=diag,cache_path=str(path)))
        if progress and (i+1)%30==0: progress(f'{cid}: local source-boundary corrections {i+1}/{len(numbers)}')
    report={'algorithm_version':4,'clip_id':cid,'frames':numbers,'code_sha256':_sha(__file__),
        'source_config_sha256':_sha(cfg_path),'baseline_metadata_sha256':_sha(metadata_path),
        'inherited_mask_code_sha256':_sha(Path(__file__).with_name('skirt_temporal_v3.py')),
        'policy':'Read published v3 masks; direct anchor registration of reviewed local source polygons; exclusion wins.',
        'diagnostics':[r['diagnostic'] for r in result]}
    (cache/'manifest.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    return result
