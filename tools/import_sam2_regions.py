"""Translate verified local tracking candidates to cache-only source polygons.

Delivery recipes are never overwritten. Each binary mask, original frame,
prompt and previous recipe remains hash-bound. All frames need visual review.
The unchanged colour engine consumes single-frame polygons, including explicit
non-colour exclusions for enclosed holes; no contour correspondence is assumed.
"""
from pathlib import Path
import argparse
import copy
import json
import cv2
import numpy as np
from PIL import Image
from build_colour_library import read, write, sha
from colour_full_masks import MATERIALS, PROTECTIONS, _validate


def polygons(mask):
    contours, _ = cv2.findContours(mask.astype(np.uint8), cv2.RETR_EXTERNAL,
                                  cv2.CHAIN_APPROX_SIMPLE)
    return [c.reshape(-1, 2).tolist() for c in contours if len(c) >= 3]


def split_binary(mask):
    """Keep outer islands and separate enclosed zero components exactly."""
    outer = polygons(mask)
    filled = np.zeros(mask.shape, np.uint8)
    if outer:
        cv2.fillPoly(filled, [np.asarray(p, np.int32) for p in outer], 1)
    holes = (filled > 0) & ~mask
    hole_polys = polygons(holes)
    reconstructed = filled.copy()
    if hole_polys:
        cv2.fillPoly(reconstructed, [np.asarray(p, np.int32) for p in hole_polys], 0)
    return outer, hole_polys, int(np.count_nonzero((reconstructed > 0) != mask))


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--library', type=Path, default=Path('丽兹素材库'))
    ap.add_argument('--id', required=True)
    ap.add_argument('--tracking', type=Path, required=True)
    ap.add_argument('--objects', nargs='+', type=int, required=True)
    ap.add_argument('--replace', nargs='*', default=[])
    ap.add_argument('--name', default='sam_candidate')
    args = ap.parse_args()
    cv2.setNumThreads(2)
    lib = args.library.resolve()
    source_recipe = lib/'统一校色/v1/材质标注'/f'{args.id}.json'
    cfg = copy.deepcopy(read(source_recipe))
    clip = cfg['clips'][args.id]
    tracked = args.tracking.resolve()
    manifest = read(tracked/'manifest.json')
    if manifest['clip_id'] != args.id or manifest['status'] != 'candidate_masks_only_pending_actual_inspection':
        raise ValueError('Finished source-bound candidate manifest required')
    count = read(lib/'人物透明序列'/args.id/'metadata.json')['frame_count']
    objects = {int(x['object_id']): x for x in manifest['objects']}
    if not set(args.objects) <= set(objects):
        raise ValueError('Unknown object ID')
    for name in args.replace:
        if name not in clip['regions']:
            raise ValueError(f'Explicit replacement region missing: {name}')
    references = {name: clip['regions'].pop(name) for name in args.replace}
    first = min(x['frame'] for x in manifest['seed_bindings'])
    candidates = {(x['direction'], x['frame'], int(x['object_id'])): x
                  for x in manifest['candidates']}
    inputs = {x['frame']: x for x in manifest['inputs']}
    lo, hi = manifest['original_frame_range']
    for name, region in references.items():
        remaining = []
        for a, b in region.get('active_ranges', [[1, count]]):
            if a < lo:
                remaining.append([a, min(b, lo-1)])
            if b > hi:
                remaining.append([max(a, hi+1), b])
        if remaining:
            retained = copy.deepcopy(region)
            retained['active_ranges'] = remaining
            clip['regions'][name+'_outside_tracking_range'] = retained
    bindings = []
    for n in range(lo, hi+1):
        source = lib/'.cache/frames'/args.id/f'frame_{n:06d}.png'
        if sha(source) != inputs[n]['original_source_sha256']:
            raise ValueError(f'Original source changed at frame {n}')
        for obj_id in args.objects:
            obj = objects[obj_id]
            role = obj.get('material', obj.get('role'))
            if role not in MATERIALS + PROTECTIONS + ('skirt_inner',):
                raise ValueError(f'Unsupported material {role}')
            direction = 'forward' if n >= first else 'backward'
            record = candidates[(direction, n, obj_id)]
            path = lib/record['path']
            if sha(path) != record['sha256']:
                raise ValueError(f'Candidate mask changed at {n}/{obj_id}')
            mask = np.asarray(Image.open(path).convert('L')) > 127
            if Image.open(source).size != (mask.shape[1], mask.shape[0]):
                raise ValueError('Candidate is not in original source coordinates')
            outer, holes, error = split_binary(mask)
            region_name = obj.get('region', f'object_{obj_id}_{role}')
            name = f'{args.name}_{region_name}_{n:06d}'
            if outer:
                clip['regions'][name] = {
                    'material': role, 'flow_strength': 0, 'margin_source_px': 0,
                    'active_ranges': [[n, n]], 'keyframes': {str(n): outer},
                    'contour_source': 'Local source video candidate; actual review pending.',
                    'candidate_source_mask_sha256': record['sha256']}
            if holes:
                # Every hole is a visible non-target candidate. It suppresses
                # skirt grading without claiming a human anatomy/material role
                # or changing its RGB. Other genuine palettes still apply.
                clip['regions'][name+'_holes'] = {
                    'material': 'gloves', 'palette_eligible': False,
                    'flow_strength': 0, 'margin_source_px': 0,
                    'active_ranges': [[n, n]], 'keyframes': {str(n): holes},
                    'contour_source': 'Enclosed binary candidate holes, white-only exclusion; no inferred anatomy.'}
            bindings.append({'frame': n, 'object_id': obj_id,
                             'original_source_sha256': inputs[n]['original_source_sha256'],
                             'candidate_mask_sha256': record['sha256'],
                             'source_pixels': record['source_pixels'],
                             'outer_islands': len(outer), 'enclosed_holes': len(holes),
                             'polygon_reconstruction_difference_pixels': error})
    clip.setdefault('tracking_reference_regions', {})[args.name] = references
    clip['geometry_status'] = 'source_tracking_candidates_pending_actual_review'
    clip.setdefault('source_tracking_candidates', {})[args.name] = {
        'status': 'candidate_geometry_only_pending_actual_review',
        'tracking_manifest_sha256': sha(tracked/'manifest.json'),
        'previous_recipe_sha256': sha(source_recipe), 'import_tool_sha256': sha(__file__),
        'model': manifest['model'], 'original_frame_range': [lo, hi],
        'objects': args.objects, 'frames': bindings}
    _validate(cfg, clip, count)
    out = lib/'.cache/sam2-local/config_candidates'/args.id/(args.name+'.json')
    write(out, cfg)
    print(out, 'candidate only; reconstruction difference',
          sum(x['polygon_reconstruction_difference_pixels'] for x in bindings), flush=True)


if __name__ == '__main__':
    main()
