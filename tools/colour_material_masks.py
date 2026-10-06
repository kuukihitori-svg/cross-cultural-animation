#!/usr/bin/env python3
"""Tracked, material-specific soft masks for the three colour pilot clips.

make_masks accepts full delivered-canvas RGB (uint8 HxWx3) and alpha (uint8
0..255 or float 0..1). It does not accept a silently cropped canvas. Pass the
returned state into the next consecutive frame, and reset it for each clip.
The function changes neither RGB nor alpha. Manual source-coordinate regions
are transformed with each clip's existing, fixed export affine transform.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import cv2
import numpy as np

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_CONFIG = PROJECT_ROOT / '丽兹素材库' / '校色样片' / 'v1' / '蒙版配置.json'
_CONFIG: dict[str, Any] | None = None
_META: dict[str, dict[str, Any]] = {}
MATERIALS = ('hair_crown', 'hair_mid', 'hair_tips', 'jacket', 'skirt',
             'cuffs', 'gloves', 'brown_boot', 'navy_boot')
SUPPORTS = MATERIALS + ('protected_face', 'protected_collar',
                        'hair_over_face_crown', 'hair_over_face_mid', 'protected_eyes')


def load_config(path: str | Path = DEFAULT_CONFIG) -> dict[str, Any]:
    global _CONFIG
    _CONFIG = json.loads(Path(path).read_text(encoding='utf-8'))
    return _CONFIG


def _metadata(clip_id: str) -> dict[str, Any]:
    if clip_id not in _META:
        path = PROJECT_ROOT / '丽兹素材库' / '人物透明序列' / clip_id / 'metadata.json'
        _META[clip_id] = json.loads(path.read_text(encoding='utf-8'))
    return _META[clip_id]


def _manual_regions(clip_id: str, frame: int, shape: tuple[int, int]) -> dict[str, np.ndarray]:
    cfg = _CONFIG or load_config()
    clip = cfg['clips'][clip_id]
    keys = sorted(int(k) for k in clip['keyframes'])
    before = max((k for k in keys if k <= frame), default=keys[0])
    after = min((k for k in keys if k >= frame), default=keys[-1])
    blend = 0.0 if before == after else (frame - before) / (after - before)
    transform = _metadata(clip_id)['transform']
    scale = float(transform['scale'])
    translation = np.asarray(transform['translation'], np.float32)
    result = {}
    for material in SUPPORTS:
        images = []
        for k in (before, after):
            image = np.zeros(shape, np.float32)
            for polygon in clip['keyframes'][str(k)].get(material, []):
                points = np.rint(np.asarray(polygon, np.float32) * scale + translation).astype(np.int32)
                cv2.fillPoly(image, [points], 1.0)
            images.append(image)
        # Soft interpolation between annotated supports, not a per-frame resize.
        result[material] = cv2.GaussianBlur(images[0] * (1 - blend) + images[1] * blend, (0, 0), 3)
    return result


def _unit(x: np.ndarray) -> np.ndarray:
    return np.clip(x, 0, 1).astype(np.float32)


def _smoothstep(lo: float, hi: float, values: np.ndarray) -> np.ndarray:
    t = _unit((values - lo) / max(hi - lo, 1e-6))
    return t * t * (3 - 2 * t)


def _current_boot_supports(alpha: np.ndarray, value: np.ndarray, non_skin: np.ndarray) -> tuple[dict[str, np.ndarray], dict[str, Any]]:
    """Reacquire the visible two boots when a colour jump defeats gray flow.

    All three configured pilot poses were manually checked: feet never exchange
    their left/right order. This condition does not generalise to turn/walk clips.
    Candidate components must reach the lower leg/foot band and be substantial;
    a dark skirt fold that does not reach that band cannot become a boot.
    """
    ys, xs = np.where(alpha > .35)
    if not len(ys):
        return {}, {'reacquired': False, 'reason': 'empty foreground'}
    head, bottom = int(ys.min()), int(ys.max())
    height = bottom - head
    upper = int(head + .72 * height)
    lower_seed = int(head + .86 * height)
    candidate = ((alpha > .75) & (value < .72) & (non_skin > .55)).astype(np.uint8)
    candidate[:upper] = 0
    count, labels, stats, _ = cv2.connectedComponentsWithStats(candidate, 8)
    components = []
    for label in range(1, count):
        if stats[label, cv2.CC_STAT_AREA] < 120:
            continue
        yv, xv = np.where(labels == label)
        low = yv >= lower_seed
        low_count = int(low.sum())
        if low_count < 100:
            continue
        components.append((low_count, float(np.median(xv[low])), label))
    components.sort(reverse=True)
    if len(components) < 2:
        # A one-pixel dark seam at the skirt hem can join the two boots near
        # their tops. Locate the two current lower-leg column groups instead.
        projection = candidate[lower_seed:].sum(axis=0)
        valid = projection > max(8, float(projection.max()) * .12)
        padded = np.r_[False, valid, False].astype(np.int8)
        starts, ends = np.where(np.diff(padded) == 1)[0], np.where(np.diff(padded) == -1)[0]
        runs = [(int(projection[lo:hi].sum()), int(lo), int(hi))
                for lo, hi in zip(starts, ends) if hi - lo >= 4]
        runs.sort(reverse=True)
        if len(runs) < 2:
            return {}, {'reacquired': False, 'reason': 'fewer than two reliable foot components', 'candidate_count': len(components)}
        runs = sorted(runs[:2], key=lambda item: item[1])
        split = (runs[0][2] + runs[1][1]) // 2
        supports = {}
        for index, (role, (_, lo, hi)) in enumerate(zip(('brown_boot', 'navy_boot'), runs)):
            support = np.zeros(alpha.shape, np.float32)
            xlo, xhi = max(0, lo - 8), min(alpha.shape[1], hi + 8)
            if index == 0:
                xhi = min(xhi, split)
            else:
                xlo = max(xlo, split)
            support[:, xlo:xhi] = candidate[:, xlo:xhi]
            supports[role] = cv2.GaussianBlur(support, (0, 0), 1.1)
        return supports, {'reacquired': True, 'left_boot_x': (runs[0][1] + runs[0][2]) / 2,
                          'right_boot_x': (runs[1][1] + runs[1][2]) / 2,
                          'method': 'current lower-leg foreground column groups after connected hem seam'}
    selected = sorted(components[:2], key=lambda item: item[1])
    if selected[1][1] - selected[0][1] < 8:
        return {}, {'reacquired': False, 'reason': 'ambiguous feet separation'}
    supports = {}
    for role, (_, _, label) in zip(('brown_boot', 'navy_boot'), selected):
        support = (labels == label).astype(np.float32)
        # Only soften the visible material boundary. Do not dilate through skin
        # or reconstruct any hidden boot pixels.
        supports[role] = cv2.GaussianBlur(support, (0, 0), 1.1)
    return supports, {'reacquired': True, 'left_boot_x': selected[0][1], 'right_boot_x': selected[1][1],
                      'method': 'current visible dark foot components, manually verified no leg-order exchange'}


def make_masks(rgb: np.ndarray, alpha: np.ndarray, clip_id: str, frame_number: int,
               state: dict[str, Any] | None = None) -> tuple[dict[str, np.ndarray], dict[str, Any], dict[str, Any]]:
    """Return float32 HxW material masks, consecutive-frame state and diagnostics.

    Mask weights describe eligible visible material, not replacement colours.
    The extra ``protected_gold`` mask is protection only and must not be graded.
    Ambiguous pixels are deliberately omitted, leaving their original RGB intact.
    """
    cfg = _CONFIG or load_config()
    if clip_id not in cfg['clips']:
        raise ValueError(f'No manually annotated pilot configuration for {clip_id}')
    if rgb.dtype != np.uint8 or rgb.ndim != 3 or rgb.shape[2] != 3:
        raise ValueError('rgb must be uint8 HxWx3 in RGB order')
    if alpha.shape != rgb.shape[:2]:
        raise ValueError('alpha and RGB shape mismatch')
    expected = tuple(reversed(_metadata(clip_id)['transform']['canvas_size']))
    if rgb.shape[:2] != expected:
        raise ValueError(f'Expected full delivered canvas {expected}; crop masks only after calling')
    a = alpha.astype(np.float32)
    if np.max(a) > 1:
        a /= 255
    a = _unit(a)
    regions = _manual_regions(clip_id, int(frame_number), rgb.shape[:2])
    work_size = (rgb.shape[1] // 4, rgb.shape[0] // 4)
    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
    gray = cv2.resize((gray.astype(np.float32) * a).astype(np.uint8), work_size, interpolation=cv2.INTER_AREA)
    continuous = bool(state and state.get('clip_id') == clip_id and state.get('frame') == frame_number - 1)
    mean_flow = 0.0
    if continuous:
        # Backward flow: for each current point sample its predecessor's support.
        flow = cv2.calcOpticalFlowFarneback(gray, state['gray'], None, 0.5, 3, 21, 3, 5, 1.2, 0)
        yy, xx = np.indices(gray.shape, dtype=np.float32)
        mx, my = xx + flow[..., 0], yy + flow[..., 1]
        foreground_small = cv2.resize(a, work_size, interpolation=cv2.INTER_AREA) > .2
        mean_flow = float(np.linalg.norm(flow, axis=2)[foreground_small].mean()) if foreground_small.any() else 0
        keyframe = str(frame_number) in cfg['clips'][clip_id]['keyframes']
        flow_weight = .55 if keyframe else .82
        for material in SUPPORTS:
            warped = cv2.remap(state['regions'][material], mx, my, cv2.INTER_LINEAR,
                               borderMode=cv2.BORDER_CONSTANT, borderValue=0)
            warped = cv2.resize(warped, (rgb.shape[1], rgb.shape[0]), interpolation=cv2.INTER_LINEAR)
            regions[material] = _unit(flow_weight * warped + (1 - flow_weight) * regions[material])
    hsv = cv2.cvtColor(rgb, cv2.COLOR_RGB2HSV).astype(np.float32)
    h, s, v = hsv[..., 0], hsv[..., 1] / 255, hsv[..., 2] / 255
    r, g, b = [rgb[..., i].astype(np.float32) / 255 for i in range(3)]
    # Warm exposed skin and metallic yellow are protection, including fingertips.
    warm = _smoothstep(.025, .09, r - b) * _smoothstep(.015, .08, g - b)
    skin = warm * _smoothstep(.40, .66, v) * (1 - _smoothstep(.57, .78, s))
    gold = warm * _smoothstep(.40, .68, v) * _smoothstep(.10, .24, s)
    gold = np.maximum(gold, ((h >= 12) & (h <= 37) & (s > .20) & (v > .43)).astype(np.float32))
    face = regions['protected_face']
    override_crown = np.zeros_like(face)
    override_mid = np.zeros_like(face)
    if clip_id == 'LZ014':
        # Manually drawn bangs and cheek locks may overlap the broad face
        # envelope. Authorise only current-frame cool hair, with independently
        # tracked eyes and the existing warm skin/gold gates still excluded.
        hair_colour = ((h >= 92) & (h <= 160) & (s > .08)
                       & (b - g > .015) & (b - r > -.025)).astype(np.float32)
        trusted = hair_colour * (1 - np.maximum(skin, gold))
        trusted *= (1 - regions['protected_eyes']) * _smoothstep(.12, .30, v)
        override_crown = _unit(regions['hair_over_face_crown'] * trusted)
        override_mid = _unit(regions['hair_over_face_mid'] * trusted)
        override = np.maximum(override_crown, override_mid)
        face = np.maximum(face * (1 - override), regions['protected_eyes'])
        regions['hair_crown'] = np.maximum(regions['hair_crown'], override_crown)
        regions['hair_mid'] = np.maximum(regions['hair_mid'], override_mid)
    collar = regions['protected_collar'] * (1 - _smoothstep(.12, .25, s)) * _smoothstep(.40, .65, v)
    non_skin = (1 - np.maximum(skin, gold)) * (1 - face) * (1 - collar)
    foreground = _smoothstep(.04, .35, a)
    # Hair includes purple/lilac and pale blue tips; upper face warm/neutral excluded.
    cool = _smoothstep(-.015, .04, b - g)
    purple_hue = _smoothstep(82, 101, h) * (1 - _smoothstep(158, 171, h))
    hair_score = np.maximum(purple_hue * _smoothstep(.05, .15, s), cool * .85) * non_skin
    # Conservative: deep jacket folds share the hair hue, but lie darker than
    # the lilac strands. Leave the ambiguous deep strand contours untouched.
    hair_score *= _smoothstep(.23, .42, v)
    if clip_id == 'LZ014':
        # Deep visible cheek strands remain hair; do not let the old jacket-
        # ambiguity value gate recreate the uncorrected blue patch here.
        hair_score = np.maximum(hair_score, np.maximum(override_crown, override_mid) * non_skin)
    jacket_score = purple_hue * _smoothstep(.09, .22, s) * (1 - _smoothstep(.49, .73, v)) * non_skin
    cloth_score = _smoothstep(.41, .70, v) * (1 - _smoothstep(.35, .60, s)) * non_skin
    dark_score = (1 - _smoothstep(.32, .53, v)) * non_skin
    current_boots, boot_diagnostics = _current_boot_supports(a, v, non_skin)
    for role, support in current_boots.items():
        regions[role] = np.maximum(regions[role], support)
    masks = {}
    for material in MATERIALS:
        score = hair_score if material.startswith('hair_') else jacket_score if material == 'jacket' else cloth_score if material == 'cuffs' else _smoothstep(.07, .17, v) * non_skin if material == 'skirt' else non_skin if material.endswith('_boot') else dark_score
        masks[material] = _unit(regions[material] * score * foreground)
    for material in ('hair_crown', 'hair_mid', 'hair_tips'):
        masks[material] *= 1 - masks['cuffs']
    # The skirt's cool folds are still cloth, even when strongly saturated or
    # relatively dark. Suppress the adjoining waist point and boot openings.
    neighbouring = np.maximum.reduce([masks[k] for k in ('jacket', 'brown_boot', 'navy_boot')])
    masks['skirt'] *= 1 - neighbouring
    # Material supports overlap only at hand-drawn boundaries. Prefer opaque cloth
    # to neighbouring hair there; then normalise total grade weights to <= 1.
    metallic_support = np.maximum(regions['jacket'], regions['skirt'])
    masks['protected_gold'] = _unit(gold * foreground * metallic_support)
    # Read-only exclusion maps expose the existing protection logic to the
    # grading engine. They are never materials to recolour.
    masks['protected_face'] = _unit(face * foreground)
    masks['protected_skin'] = _unit(skin * foreground)
    masks['protected_white_bow'] = _unit(collar * foreground)
    summed = sum(masks[m] for m in MATERIALS)
    divisor = np.maximum(1, summed)
    for material in MATERIALS:
        masks[material] /= divisor
    next_state = {'clip_id': clip_id, 'frame': int(frame_number), 'gray': gray,
                  'regions': {k: cv2.resize(vv, work_size, interpolation=cv2.INTER_AREA) for k, vv in regions.items()}}
    diagnostics = {'mask_algorithm_version': 5, 'clip_id': clip_id, 'frame': int(frame_number), 'continuous_flow': continuous,
                   'mean_flow_quarter_canvas_px': mean_flow, 'coordinate_space': 'full_export_canvas',
                   'mask_pixels_gt_05': {k: int(np.count_nonzero(m > .5)) for k, m in masks.items()},
                   'protected_pixels_gt_05': int(np.count_nonzero(masks['protected_gold'] > .5)),
                   'current_boot_tracking': boot_diagnostics,
                   'note': 'Conservative tracked local masks; uncertain pixels retain source RGB.'}
    return masks, next_state, diagnostics
