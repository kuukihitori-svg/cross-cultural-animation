"""Independent source-boundary masks for the complete Liz library.

Unlike the three pilot engines, this module needs no previous skirt mask and
has no recursive tracking state or screen-left boot assumption.  Regions are
visible, explicitly annotated material instances in original source pixels.
For each requested frame, register the two immutable bracketing anchors
directly to that frame; signed distances and existing fixed export transforms
are the only geometry operations.  The module never edits RGB or alpha.

Configuration schema (one region instance may contain multiple corresponding
polygons, but splitting disconnected limbs into instances is preferable)::

    {"version": 1, "coordinate_space": "original_source_pixels",
     "flow_strength": 1.5, "manual_anchor_weight": .15,
     "flow_max_source_px": 12, "inward_feather_px": 2,
     "clips": {"LZ002": {
       "source_metadata_sha256": "...", "geometry_status": "annotated_pending_review",
       "regions": {"front_skirt": {
         "material": "skirt", "keyframes": {"1": [[[x,y], ...]],
                                               "121": [[[x,y], ...]]},
         "active_ranges": [[1,121]], "margin_source_px": 0},
         "character_right_boot": {"material": "brown_boot", ...},
         "exposed_left_knee": {"material": "protected_skin", ...},
         "held_prop": {"material": "protected_other", ...}},
       "inner_start_source_y": {"1": 520, "121": 520}}}}

All active ranges require bounding annotations; visible topology changes must
be separate instances/ranges, not silently matched across a missing polygon.
``skirt_inner`` regions are optional explicit inner-cloth supports.  Otherwise
the optional inner-start curve and the frozen v3 inner-cloth colour cue supply
the same pale-lavender weighting used in the approved pilots.  Colour cues do
not establish skirt/material eligibility.  Prop/eyes/skin/bow protection is
explicit, never inferred as human anatomy by a global hue classifier.
"""
from __future__ import annotations

from collections import OrderedDict
from collections.abc import Callable, Iterator
import hashlib
import json
from pathlib import Path
from typing import Any

import cv2
import numpy as np
from PIL import Image

from skirt_temporal_v3 import _flow_pair, _resample_polygon, _sdf, _step, _warp


MATERIALS = ('hair_crown', 'hair_mid', 'hair_tips', 'jacket', 'skirt',
             'cuffs', 'gloves', 'brown_boot', 'navy_boot')
PROTECTIONS = ('protected_face', 'protected_skin', 'protected_white_bow',
               'protected_eyes', 'protected_other', 'protected_gold')
REGION_MATERIALS = MATERIALS + PROTECTIONS + ('skirt_inner',)


def _sha(path: str | Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _active(region: dict, frame: int, count: int) -> bool:
    return any(int(lo) <= frame <= int(hi)
               for lo, hi in region.get('active_ranges', [[1, count]]))


def _validate(config: dict, clip: dict, count: int) -> None:
    if config.get('coordinate_space') != 'original_source_pixels':
        raise ValueError('Explicit original_source_pixels annotations are required')
    if not isinstance(clip.get('regions'), dict) or not clip['regions']:
        raise ValueError('No explicit material geometry is configured')
    priorities=clip.get('material_priority',{})
    if not isinstance(priorities,dict) or set(priorities)-{'cuffs_over_hair','cuffs_over_gloves','cuffs_over_jacket'} or any(not isinstance(v,bool) for v in priorities.values()):
        raise ValueError('Optional cuff priorities require explicit boolean switches')
    for name, region in clip['regions'].items():
        if region.get('material') not in REGION_MATERIALS:
            raise ValueError(f'{name}: unsupported material {region.get("material")}')
        keys = region.get('keyframes', {})
        if not keys:
            raise ValueError(f'{name}: keyframes are required')
        ordered = sorted(map(int, keys))
        if ordered[0] < 1 or ordered[-1] > count:
            raise ValueError(f'{name}: keyframe outside source frame range')
        for number in ordered:
            polygons = keys[str(number)]
            if not isinstance(polygons, list) or not polygons:
                raise ValueError(f'{name} #{number}: visible polygons are required')
            for polygon in polygons:
                points = np.asarray(polygon, np.float32)
                if points.ndim != 2 or points.shape[1] != 2 or len(points) < 3 or not np.isfinite(points).all():
                    raise ValueError(f'{name} #{number}: invalid source polygon')
        lengths = {len(keys[str(number)]) for number in ordered}
        if len(lengths) != 1:
            raise ValueError(f'{name}: split changing visible topology into instances')
        for lo, hi in region.get('active_ranges', [[1, count]]):
            if not 1 <= int(lo) <= int(hi) <= count:
                raise ValueError(f'{name}: invalid active frame range')
            if ordered[0] > int(lo) or ordered[-1] < int(hi):
                raise ValueError(f'{name}: active range is not bracketed by source annotations')
        for parameter in ('flow_strength', 'manual_anchor_weight', 'flow_max_source_px', 'margin_source_px'):
            if parameter in region and (not np.isfinite(region[parameter]) or float(region[parameter]) < 0):
                raise ValueError(f'{name}: {parameter} must be finite and nonnegative')


def _interpolated_polygons(region: dict, frame: int):
    keys = sorted(map(int, region['keyframes']))
    lo = max((k for k in keys if k <= frame), default=keys[0])
    hi = min((k for k in keys if k >= frame), default=keys[-1])
    t = 0. if lo == hi else (frame - lo) / (hi - lo)
    result = []
    for a, b in zip(region['keyframes'][str(lo)], region['keyframes'][str(hi)]):
        a, b = np.asarray(a, np.float32), np.asarray(b, np.float32)
        if a.shape != b.shape:
            a, b = _resample_polygon(a), _resample_polygon(b)
        result.append(a * (1-t) + b * t)
    return result, lo, hi, t


def _roi(meta: dict, clip: dict, pad: int = 20) -> tuple[int, int, int, int]:
    transform = meta['transform']
    scale, shift = float(transform['scale']), np.asarray(transform['translation'])
    annotated = np.concatenate([np.asarray(polygon, np.float32)
        for region in clip['regions'].values()
        for polygons in region['keyframes'].values() for polygon in polygons])
    # The original union foreground includes hands/hair/props between keys.
    ux0, uy0, ux1, uy1 = transform['union_bbox']
    points = np.vstack((annotated, [[ux0, uy0], [ux1, uy1]])) * scale + shift
    lo, hi = np.floor(points.min(axis=0)).astype(int)-pad, np.ceil(points.max(axis=0)).astype(int)+pad+1
    width, height = map(int, transform['canvas_size'])
    return max(0, int(lo[0])), max(0, int(lo[1])), min(width, int(hi[0])), min(height, int(hi[1]))


def _scalar_curve(keys: dict[str, float], frame: int) -> float:
    ordered = sorted(map(int, keys))
    lo = max((k for k in ordered if k <= frame), default=ordered[0])
    hi = min((k for k in ordered if k >= frame), default=ordered[-1])
    t = 0. if lo == hi else (frame-lo)/(hi-lo)
    return float(keys[str(lo)])*(1-t)+float(keys[str(hi)])*t


def _region_sdf(polygons, shape):
    """Same capped distance field, calculated only near this region's bounds."""
    points = np.concatenate(polygons)
    lo = np.floor(points.min(axis=0)).astype(int)-50
    hi = np.ceil(points.max(axis=0)).astype(int)+51
    x0,y0 = max(0,int(lo[0])),max(0,int(lo[1]))
    x1,y1 = min(shape[1],int(hi[0])),min(shape[0],int(hi[1]))
    result = np.full(shape,-40.,np.float32)
    if x1>x0 and y1>y0:
        offset=np.array([x0,y0],np.float32)
        result[y0:y1,x0:x1]=_sdf([p-offset for p in polygons],(y1-y0,x1-x0))
    return result


def iter_full_masks(library: Path, cid: str, cache: Path, *, config_path: Path,
                    frame_numbers: list[int] | None = None,
                    progress: Callable[[str], None] | None = None
                    ) -> Iterator[dict[str, Any]]:
    """Yield ROI rows for the unified palette/white-skirt builder.

    Every row includes ``material_masks`` (9 materials + explicit protections),
    ``skirt``/``inner`` float32, and hard uint8 {0,1} ``protected_jacket``,
    ``extra_protection``/``protected_nonskirt``.  Protection means only that
    white-skirt processing is blocked; jacket/cuffs/boots can still receive
    their own material palette grade.  Use explicit protection maps to block
    both stages.  Memory contains a small source-image LRU and flows for only
    the current target frame.  The caller must exhaust this iterator to write
    its completed cache manifest; no visual-review status is inferred here.
    """
    library, cache, config_path = Path(library), Path(cache), Path(config_path)
    config_hash, code_hash = _sha(config_path), _sha(__file__)
    utility_hash = _sha(Path(__file__).with_name('skirt_temporal_v3.py'))
    config = json.loads(config_path.read_text(encoding='utf-8'))
    clip = config['clips'][cid]
    meta_path = library/'人物透明序列'/cid/'metadata.json'
    meta = json.loads(meta_path.read_text(encoding='utf-8'))
    if clip.get('source_metadata_sha256') and clip['source_metadata_sha256'] != _sha(meta_path):
        raise ValueError(f'{cid}: source metadata binding changed')
    count = int(meta['frame_count'])
    _validate(config, clip, count)
    numbers = frame_numbers or [int(row['frame']) for row in meta['frames']]
    if numbers != sorted(set(numbers)) or any(not 1 <= n <= count for n in numbers):
        raise ValueError('Frame numbers must be unique, increasing and in source range')
    roi = _roi(meta, clip)
    x0, y0, x1, y1 = roi
    shape = y1-y0, x1-x0
    scale = float(meta['transform']['scale'])
    offset = np.asarray(meta['transform']['translation'], np.float32)-np.asarray(roi[:2], np.float32)
    feather = max(.1, float(config.get('inward_feather_px', 2.)))
    cache.mkdir(parents=True, exist_ok=True)
    pictures: OrderedDict[int, tuple] = OrderedDict()
    diagnostics, frame_bindings = [], []
    def picture(n):
        if n not in pictures:
            path = library/'人物透明序列'/cid/f'frame_{n:06d}.png'
            rgba = np.asarray(Image.open(path).convert('RGBA'))[y0:y1, x0:x1].copy()
            expected = (meta['transform']['canvas_size'][1], meta['transform']['canvas_size'][0])
            with Image.open(path) as im:
                if (im.height, im.width) != expected:
                    raise ValueError(f'{cid} #{n}: delivered source canvas changed')
            pictures[n] = rgba, cv2.cvtColor(rgba[...,:3], cv2.COLOR_RGB2GRAY)
        pictures.move_to_end(n)
        while len(pictures) > 24:
            pictures.popitem(last=False)
        return pictures[n]
    for index, n in enumerate(numbers):
        rgba, gray = picture(n)
        alpha = rgba[...,3]
        foreground = alpha > 0
        flows, role_rows = {}, {}
        weights = {role: np.zeros(shape, np.float32) for role in MATERIALS + PROTECTIONS + ('skirt_inner',)}
        hard = {role: np.zeros(shape, bool) for role in MATERIALS + PROTECTIONS + ('skirt_inner',)}
        palette_hard = {role: np.zeros(shape, bool) for role in MATERIALS}
        for name, region in clip['regions'].items():
            if not _active(region, n, count):
                continue
            polygons, lo, hi, t = _interpolated_polygons(region, n)
            d = _region_sdf([p*scale+offset for p in polygons], shape)
            strength = float(region.get('flow_strength', config.get('flow_strength', 1.5)))
            anchor_weight = float(region.get('manual_anchor_weight', config.get('manual_anchor_weight', .15)))
            if hi != lo and strength > 0:
                if anchor_weight <= 0:
                    raise ValueError('A positive immutable manual anchor weight is required')
                numerator, denominator = d*anchor_weight, np.full(shape, anchor_weight, np.float32)
                for anchor, timeweight in ((lo, 1-t), (hi, t)):
                    if timeweight <= 0:
                        continue
                    if anchor not in flows:
                        source, sourcegray = picture(anchor)
                        flows[anchor] = _flow_pair(sourcegray, gray, source[...,3]/255., alpha/255.,
                                                  float(config.get('flow_scale', .5)))
                    pair = flows[anchor]
                    annotated = [np.asarray(p, np.float32)*scale+offset for p in region['keyframes'][str(anchor)]]
                    registered = _warp(_region_sdf(annotated, shape), pair['backward'])
                    limit = float(region.get('flow_max_source_px', config.get('flow_max_source_px', 12.)))*scale
                    registered = d+np.clip(registered-d, -limit, limit)
                    confidence = strength*timeweight*pair['backward_confidence']
                    numerator += registered*confidence
                    denominator += confidence
                d = numerator/denominator
            material = region['material']
            # Explicit exclusions retain every shadow/highlight in the traced
            # material, rather than thresholding warm skin or dark boots.
            margin = float(region.get('margin_source_px', 0. if material.startswith('skirt') else .8))*scale
            support = (d >= -margin) & foreground
            weight = _step(-margin, feather, d)*foreground
            hard[material] |= support
            palette_eligible = region.get('palette_eligible', True)
            if not isinstance(palette_eligible, bool):
                raise ValueError(f'{name}: palette_eligible must be boolean')
            if not palette_eligible and (material not in MATERIALS or material == 'skirt'):
                raise ValueError(f'{name}: palette-only suppression is for non-skirt material guards')
            if palette_eligible:
                weights[material] = np.maximum(weights[material], weight)
                if material in palette_hard: palette_hard[material] |= support
            role_rows[name] = {'material': material, 'anchors': [lo, hi],
                               'palette_eligible': palette_eligible,
                               'support_pixels': int(support.sum()),
                               'direct_registration': bool(hi != lo and strength > 0)}
        skirt_hard = hard['skirt'] | hard['skirt_inner']
        nonskirt = np.zeros(shape, bool)
        for role in MATERIALS + PROTECTIONS:
            if role != 'skirt':
                nonskirt |= hard[role]
        nonskirt &= foreground
        coat = hard['jacket'] & foreground
        safe = ~nonskirt & foreground
        skirt = np.maximum(weights['skirt'], weights['skirt_inner'])*safe
        clearance = cv2.distanceTransform((~nonskirt).astype(np.uint8), cv2.DIST_L2, 5)
        skirt *= _step(0., feather, clearance)
        inner = np.minimum(weights['skirt_inner'], skirt)
        if 'inner_start_source_y' in clip:
            hem = _scalar_curve(clip['inner_start_source_y'], n)*scale+meta['transform']['translation'][1]-y0
            yy = np.arange(shape[0], dtype=np.float32)[:,None]
            rgb = rgba[...,:3].astype(np.float32)/255
            automatic_inner = skirt*_step(hem-3, hem+7, yy)*_step(.012, .06, rgb[...,2]-rgb[...,1])*(1-_step(.62, .83, rgb.max(axis=-1)))
            inner = np.maximum(inner, automatic_inner)
        # Explicit global protection is hard and applies to every palette.
        global_protection = np.zeros(shape, bool)
        for role in PROTECTIONS:
            global_protection |= hard[role]
        material_masks = {role: weights[role].copy() for role in MATERIALS + PROTECTIONS}
        # Hue detects metallic details only inside the annotated coat.  It
        # cannot identify materials, remove skin protection, or block cloth.
        hsv = cv2.cvtColor(rgba[...,:3], cv2.COLOR_RGB2HSV)
        gold = (hsv[...,0] >= 12) & (hsv[...,0] <= 42) & (hsv[...,1] > 35) & (hsv[...,2] > 61) & palette_hard['jacket']
        material_masks['protected_gold'] = np.maximum(hard['protected_gold'], gold).astype(np.float32)
        material_masks['skirt'] = skirt
        for role in MATERIALS:
            if role == 'skirt':
                continue
            # Explicit non-skirt material geometry has priority over a cloth
            # support outline. The same priority already removes these pixels
            # from skirt above; it must not also cancel their own palette.
            material_masks[role][global_protection] = 0
        # The accepted pilot palette also suppresses hair at actual cuffs.
        # Opt in only after the cuff's visible source outline has been traced;
        # broad white-only guards do not enter palette_hard and cannot win.
        priorities=clip.get('material_priority',{})
        actual_cuff=palette_hard['cuffs']
        if priorities.get('cuffs_over_hair',False):
            for role in ('hair_crown','hair_mid','hair_tips'):material_masks[role][actual_cuff]=0
        if priorities.get('cuffs_over_gloves',False):material_masks['gloves'][actual_cuff]=0
        if priorities.get('cuffs_over_jacket',False):material_masks['jacket'][actual_cuff]=0
        for role in PROTECTIONS:
            # Hard explicit anatomy/prop/bow masks are passed without opacity
            # attenuation, so even partially transparent source edges retain RGB.
            if role != 'protected_gold':
                material_masks[role] = hard[role].astype(np.float32)
        extra = nonskirt & ~coat
        diagnostic = {'algorithm_version': 1, 'frame': n, 'roi_xyxy': list(roi),
                      'source_annotation_coordinates': True, 'independent_region_keyframes': True,
                      'no_recursive_tracking': True, 'no_keyframe_reset': True,
                      'roles': role_rows, 'skirt_pixels_gt_05': int((skirt>.5).sum()),
                      'protected_nonskirt_pixels': int(nonskirt.sum()),
                      'coat_skirt_overlap': int((coat & (skirt>0)).sum()),
                      'protected_skirt_overlap': int((nonskirt & (skirt>0)).sum()),
                      'annotation_status': clip.get('geometry_status', 'unreviewed'),
                      'explicit_material_priority':priorities,
                      'feather_policy': 'Editable material side only; hard explicit non-skirt regions win.'}
        assert diagnostic['protected_skirt_overlap'] == 0
        name = f'frame_{n:06d}'
        path = cache/f'{name}.npz'
        np.savez_compressed(path, skirt=skirt, inner=inner, protected_jacket=coat.astype(np.uint8),
                 extra_protection=extra.astype(np.uint8), protected_nonskirt=nonskirt.astype(np.uint8),
                 roi_xyxy=np.asarray(roi), frame=n,
                 **{f'material_{role}': value for role, value in material_masks.items()})
        diagnostics.append(diagnostic)
        frame_bindings.append({'frame': n, 'source_rgba_sha256': _sha(library/'人物透明序列'/cid/f'{name}.png'),
                               'mask_cache_sha256': _sha(path)})
        yield {'frame': n, 'roi_xyxy': list(roi), 'skirt': skirt, 'inner': inner,
               'protected_jacket': coat.astype(np.uint8), 'extra_protection': extra.astype(np.uint8),
               'protected_nonskirt': nonskirt.astype(np.uint8), 'material_masks': material_masks,
               'diagnostic': diagnostic, 'cache_path': str(path)}
        if progress and (index+1)%30 == 0:
            progress(f'{cid}: source-boundary material masks {index+1}/{len(numbers)}')
    if (_sha(config_path) != config_hash or _sha(__file__) != code_hash or
            _sha(Path(__file__).with_name('skirt_temporal_v3.py')) != utility_hash):
        raise RuntimeError('Mask configuration or engine changed during the clip build')
    manifest = {'version': 1, 'clip_id': cid, 'frames': numbers, 'roi_xyxy': list(roi),
                'source_metadata_sha256': _sha(meta_path), 'source_config_sha256': config_hash,
                'code_sha256': code_hash,
                'distance_flow_utility_sha256': utility_hash,
                'annotation_status': clip.get('geometry_status', 'unreviewed'),
                'review_status': 'geometry_processing_complete_visual_review_required',
                'policy': 'Independent explicit source material geometry; direct immutable anchor registration; non-skirt protection wins.',
                'bindings': frame_bindings, 'diagnostics': diagnostics}
    (cache/'manifest.json').write_text(json.dumps(manifest, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')


def build_full_masks(library: Path, cid: str, cache: Path, *, config_path: Path,
                     frame_numbers: list[int] | None = None,
                     progress: Callable[[str], None] | None = None) -> list[dict[str, Any]]:
    """Compatibility list wrapper; use iter_full_masks for bounded memory."""
    return list(iter_full_masks(library, cid, cache, config_path=config_path,
                               frame_numbers=frame_numbers, progress=progress))
