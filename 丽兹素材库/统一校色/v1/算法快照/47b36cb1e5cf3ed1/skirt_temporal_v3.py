#!/usr/bin/env python3
"""Offline continuous skirt masks; frozen v2 files are read-only inputs.

build_temporal_masks(library, cid, cache) returns ROI-sized arrays for each
frame. The baseline interpolates source-coordinate vertices at subpixel
precision, independently for skirt, coat hem, cuffs, hands and boots. There is
no recursive quarter-size mask and no keyframe reset. Optional bidirectional
flow only refines signed distances locally, after forward/backward and image
consistency checks. This module changes no source RGB, alpha or geometry.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any, Callable

import cv2
import numpy as np
from PIL import Image

PROJECT_ROOT = Path(__file__).resolve().parents[1]
GEOMETRY_ROLES = ('skirt', 'jacket', 'cuffs', 'gloves', 'brown_boot', 'navy_boot')

# Independently inspected original-frame cuff profiles. The old four-point
# supports cut through the actual cuff cloth and cannot be treated as truth.
# Each reference is transferred to the current annotated key's cuff quad;
# then the corrected vertices are interpolated continuously between keys.
CUFF_REFERENCES = {
    'LZ009': (31, [
        [[109,350],[132,354],[144,366],[145,382],[133,388],[124,379],[107,371]],
        [[247,352],[270,351],[273,374],[258,382],[250,383],[236,372],[234,360]],
    ]),
    'LZ014': (91, [
        [[438,313],[455,316],[481,330],[480,345],[468,360],[452,352],[437,342],[433,330]],
        [[636,319],[654,320],[660,330],[660,349],[642,351],[629,362],[614,355],[608,336]],
    ]),
}


def _sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def _step(lo: float, hi: float, x: np.ndarray) -> np.ndarray:
    t = np.clip((x - lo) / (hi - lo), 0, 1)
    return (t * t * (3 - 2 * t)).astype(np.float32)


def _resample_polygon(p: np.ndarray, count: int = 32) -> np.ndarray:
    q = np.concatenate((p, p[:1]))
    lengths = np.linalg.norm(np.diff(q, axis=0), axis=1)
    cumulative = np.r_[0., np.cumsum(lengths)]
    at = np.linspace(0, cumulative[-1], count, endpoint=False)
    return np.stack([np.interp(at, cumulative, q[:, c]) for c in range(2)], axis=1).astype(np.float32)


def _key_pair(clip: dict[str, Any], n: int) -> tuple[dict, dict, float]:
    keys = sorted(map(int, clip['keyframes']))
    before = max((k for k in keys if k <= n), default=keys[0])
    after = min((k for k in keys if k >= n), default=keys[-1])
    t = 0. if before == after else (n - before) / (after - before)
    return clip['keyframes'][str(before)], clip['keyframes'][str(after)], t


def _corrected_cuffs(clip: dict, key: dict, cid: str) -> list[np.ndarray]:
    if cid not in CUFF_REFERENCES:
        return [np.asarray(p, np.float32) for p in key['cuffs']]
    reference_frame, profiles = CUFF_REFERENCES[cid]
    old_reference = clip['keyframes'][str(reference_frame)]['cuffs']
    result = []
    for index, profile in enumerate(profiles):
        old = np.asarray(old_reference[index], np.float32)
        target = np.asarray(key['cuffs'][index], np.float32)
        design = np.column_stack((old, np.ones(len(old))))
        affine, _, _, _ = np.linalg.lstsq(design, target, rcond=None)
        points = np.column_stack((np.asarray(profile, np.float32), np.ones(len(profile)))) @ affine
        result.append(points.astype(np.float32))
    return result


def _polygons(clip: dict, n: int, role: str, cid: str) -> list[np.ndarray]:
    left, right, t = _key_pair(clip, n)
    if role == 'cuffs':
        lp, rp = _corrected_cuffs(clip, left, cid), _corrected_cuffs(clip, right, cid)
        return [a * (1-t) + b * t for a, b in zip(lp, rp)]
    result = []
    for i, p in enumerate(left[role]):
        lp, rp = np.asarray(p, np.float32), np.asarray(right[role][i], np.float32)
        if lp.shape != rp.shape:
            lp, rp = _resample_polygon(lp), _resample_polygon(rp)
        result.append(lp * (1 - t) + rp * t)
    return result


def _expanded_skirt(p: np.ndarray, clip: dict) -> np.ndarray:
    p = p.copy()
    low, high = float(p[:, 1].min()), float(p[:, 1].max())
    p[:, 1] += clip['rear_hem_extension_source_px'] * np.clip(
        (p[:, 1] - (low + .65 * (high - low))) / max(.35 * (high - low), 1), 0, 1)
    p[p[:, 1] <= low + 4, 1] -= clip.get('waist_extension_source_px', 8.)
    return p


def _sdf(polygons: list[np.ndarray], shape: tuple[int, int]) -> np.ndarray:
    coverage = np.zeros(shape, np.uint8)
    for p in polygons:
        # OpenCV's fixed-point antialiasing keeps interpolated vertices
        # continuous instead of rounding every frame to an integer pixel.
        cv2.fillPoly(coverage, [np.rint(p * 256).astype(np.int32)], 255,
                     lineType=cv2.LINE_AA, shift=8)
    inside = (coverage >= 128).astype(np.uint8)
    distance = (cv2.distanceTransform(inside, cv2.DIST_L2, 5) -
                cv2.distanceTransform(1 - inside, cv2.DIST_L2, 5))
    distance += .5 - inside
    partial = (coverage > 0) & (coverage < 255)
    distance[partial] = coverage[partial].astype(np.float32) / 255 - .5
    return np.clip(distance, -40, 40).astype(np.float32)


def _manual_distances(clip: dict, n: int, transform: dict, roi: tuple[int, int, int, int], cid: str) -> dict[str, np.ndarray]:
    x0, y0, x1, y1 = roi
    shape = y1 - y0, x1 - x0
    scale = float(transform['scale'])
    shift = np.asarray(transform['translation'], np.float32) - np.asarray(roi[:2], np.float32)
    result = {}
    for role in GEOMETRY_ROLES:
        if role == 'jacket':
            a, b, t = _key_pair(clip, n)
            points = (np.asarray(a['jacket_hem_polyline'], np.float32) * (1 - t) +
                      np.asarray(b['jacket_hem_polyline'], np.float32) * t) * scale + shift
            polygon = np.concatenate((np.asarray([[0, 0], [0, points[0, 1]]], np.float32),
                points, np.asarray([[shape[1] - 1, points[-1, 1]], [shape[1] - 1, 0]], np.float32)))
            result[role] = _sdf([polygon], shape)
        else:
            polygons = _polygons(clip, n, role, cid)
            if role == 'skirt':
                polygons = [_expanded_skirt(p, clip) for p in polygons]
            result[role] = _sdf([p * scale + shift for p in polygons], shape)
    return result


def _warp(array: np.ndarray, flow: np.ndarray) -> np.ndarray:
    yy, xx = np.indices(array.shape[:2], dtype=np.float32)
    return cv2.remap(array, xx + flow[..., 0], yy + flow[..., 1], cv2.INTER_LINEAR,
                     borderMode=cv2.BORDER_REPLICATE)


def _flow_pair(previous: np.ndarray, current: np.ndarray, a0: np.ndarray, a1: np.ndarray,
               flow_scale: float) -> dict[str, np.ndarray]:
    height, width = previous.shape
    size = max(16, round(width * flow_scale)), max(16, round(height * flow_scale))
    p = cv2.resize(previous, size, interpolation=cv2.INTER_AREA)
    q = cv2.resize(current, size, interpolation=cv2.INTER_AREA)
    algo = cv2.DISOpticalFlow_create(cv2.DISOPTICAL_FLOW_PRESET_MEDIUM)
    forward = algo.calc(p, q, None)
    backward = algo.calc(q, p, None)
    forward = cv2.resize(forward, (width, height), interpolation=cv2.INTER_LINEAR)
    backward = cv2.resize(backward, (width, height), interpolation=cv2.INTER_LINEAR)
    forward[..., 0] *= width / size[0]
    forward[..., 1] *= height / size[1]
    backward[..., 0] *= width / size[0]
    backward[..., 1] *= height / size[1]
    output = dict(forward=forward, backward=backward)
    for direction, f, other, src, target, aa, ab in (
        ('forward_confidence', forward, backward, current, previous, a1, a0),
        ('backward_confidence', backward, forward, previous, current, a0, a1)):
        error = np.linalg.norm(f + _warp(other, f), axis=-1)
        photo = np.abs(target.astype(np.float32) - _warp(src.astype(np.float32), f))
        confident = np.exp(-(error / 1.5) ** 2) * np.exp(-photo / 24.)
        confident *= (ab > .05) & (_warp(aa, f) > .05)
        output[direction] = confident.astype(np.float32)
    return output


def _edge_refine(sdf: np.ndarray, gray: np.ndarray, radius: float, strength: float = .25) -> np.ndarray:
    """Small normal-direction fit in the annotated boundary band only.

    This detects existing RGB edges as measurement evidence. It never turns
    pixels into jacket/skirt according to their hue or blurs delivered RGB.
    """
    smooth = cv2.GaussianBlur(gray.astype(np.float32), (0, 0), .65)
    gx = cv2.Sobel(smooth, cv2.CV_32F, 1, 0, ksize=3) / 8
    gy = cv2.Sobel(smooth, cv2.CV_32F, 0, 1, ksize=3) / 8
    sy, sx = np.gradient(sdf)
    norm = np.maximum(np.hypot(sx, sy), 1e-5)
    nx, ny = sx / norm, sy / norm
    yy, xx = np.indices(gray.shape, dtype=np.float32)
    bx, by = xx - sdf * nx, yy - sdf * ny
    scores, shifts = [], np.linspace(-radius, radius, 7, dtype=np.float32)
    for k in shifts:
        mx, my = bx + k * nx, by + k * ny
        dx = cv2.remap(gx, mx, my, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
        dy = cv2.remap(gy, mx, my, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
        scores.append(np.abs(dx * nx + dy * ny) - 1.5 * abs(k))
    scores = np.stack(scores)
    winner = scores.argmax(axis=0)
    correction = shifts[winner]
    useful = (np.abs(sdf) < radius + 2) & (scores.max(axis=0) > 5)
    return (sdf - correction * strength * useful).astype(np.float32)


def _extra_protection(rgb: np.ndarray, a: np.ndarray, sdf: dict[str, np.ndarray],
                       scale: float) -> np.ndarray:
    boots = np.maximum(sdf['brown_boot'], sdf['navy_boot']) > -1.0
    gloves = sdf['gloves'] > -1.5
    cuff = sdf['cuffs'] > -2.0
    radius = max(1, round(8 * scale))
    legs = cv2.dilate(boots.astype(np.uint8), np.ones((1, radius * 2 + 1), np.uint8)).astype(bool)
    search = legs.copy()
    shift = max(1, round(28 * scale))
    search[:-shift] |= legs[shift:]
    r, g, b = [rgb[..., i].astype(np.float32) / 255 for i in range(3)]
    value = rgb.max(axis=-1).astype(np.float32) / 255
    seeds = (r - g > .13) & (r - b > .20) & (g - b > .08) & (value > .55) & (search | gloves)
    candidate = ((r - g > .025) & (r - b > .06) & (g - b > .015) &
                 (value > .20) & (search | gloves) & (a > 0)).astype(np.uint8)
    count, labels, stats, _ = cv2.connectedComponentsWithStats(candidate, 8)
    skin = np.zeros(a.shape, np.uint8)
    for label in range(1, count):
        if stats[label, cv2.CC_STAT_AREA] >= 12 and np.count_nonzero(seeds & (labels == label)) >= 5:
            skin[labels == label] = 1
    skin = cv2.dilate(skin, np.ones((5, 5), np.uint8)).astype(bool)
    yy = np.arange(a.shape[0], dtype=np.float32)[:, None]
    tops = np.where(boots, yy, np.inf).min(axis=0)
    knee_end = np.where(skin & search, yy, -1).max(axis=0)
    boot_start = np.where(knee_end >= 0, knee_end + 2, tops + 21 * scale)
    dark_boot = legs & ((value < .43) | (yy >= boot_start))
    return ((skin | gloves | cuff | dark_boot) & (a > 0)).astype(np.uint8)


def build_temporal_masks(library: Path, cid: str, cache: Path, *, flow_scale: float = .5,
                         flow_refine: float = .12, edge_refine: float = .20,
                         feather_px: float = 3., frame_numbers: list[int] | None = None,
                         progress: Callable[[str], None] | None = None) -> list[dict[str, Any]]:
    """Build one clip offline, returning full-resolution ROI arrays.

    Each row contains frame, roi_xyxy, skirt/inner float32 ROI,
    protected_jacket/extra_protection uint8 {0,1} ROI, diagnostic and cache_path.
    Alpha is read-only. v2 masks are comparison evidence, not a constraint on
    repaired eligibility. Set flow_refine=edge_refine=0 for the pure manual
    continuous baseline. No image/video deliverables are exported here.
    """
    library, cache = Path(library), Path(cache)
    v1, v2 = library / '校色样片' / 'v1', library / '校色样片' / 'v2'
    config_path = v2 / '裙子蒙版配置.json'
    config = json.loads(config_path.read_text(encoding='utf-8'))
    clip = config['clips'][cid]
    metadata_path = library / '人物透明序列' / cid / 'metadata.json'
    metadata = json.loads(metadata_path.read_text(encoding='utf-8'))
    transform, scale = metadata['transform'], float(metadata['transform']['scale'])
    v2_meta = json.loads((v2 / '人物透明序列' / cid / 'metadata.json').read_text(encoding='utf-8'))
    roi = tuple(map(int, v2_meta['frames'][0]['mask_diagnostics']['roi_xyxy']))
    x0, y0, x1, y1 = roi
    numbers = frame_numbers or [int(f['frame']) for f in metadata['frames']]
    if numbers != sorted(set(numbers)):
        raise ValueError('frame_numbers must be unique and increasing')
    cache.mkdir(parents=True, exist_ok=True)
    source, alphas, grays, manual = [], [], [], []
    for n in numbers:
        rgba = np.asarray(Image.open(v1 / '人物透明序列' / cid / f'frame_{n:06d}.png').convert('RGBA'))
        rgb = rgba[y0:y1, x0:x1, :3].copy()
        alpha = rgba[y0:y1, x0:x1, 3].astype(np.float32) / 255
        source.append(rgb)
        alphas.append(alpha)
        grays.append(cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY))
        manual.append(_manual_distances(clip, n, transform, roi, cid))
    pairs = []
    for i in range(1, len(numbers)):
        if numbers[i] != numbers[i - 1] + 1:
            pairs.append(None)
        else:
            pairs.append(_flow_pair(grays[i - 1], grays[i], alphas[i - 1], alphas[i], flow_scale))
        if progress and i % 30 == 0:
            progress(f'{cid}: bidirectional ROI flow {i}/{len(numbers)-1}')
    result = []
    for i, n in enumerate(numbers):
        distances = {k: v.copy() for k, v in manual[i].items()}
        confidence_sum = np.zeros(alphas[i].shape, np.float32)
        for role in GEOMETRY_ROLES:
            numerator, denominator = distances[role].copy(), np.ones(alphas[i].shape, np.float32)
            for neighbor, pair_index, direction, ckey in (
                (i - 1, i - 1, 'backward', 'backward_confidence'),
                (i + 1, i, 'forward', 'forward_confidence')):
                if not 0 <= neighbor < len(numbers) or not 0 <= pair_index < len(pairs) or pairs[pair_index] is None:
                    continue
                p = pairs[pair_index]
                weight = flow_refine * p[ckey]
                transported = _warp(manual[neighbor][role], p[direction])
                # A neighbor can refine a normal distance by at most 1.5 px;
                # the immutable manual model remains the main boundary.
                transported = distances[role] + np.clip(transported - distances[role], -1.5, 1.5)
                numerator += transported * weight
                denominator += weight
                if role == 'skirt':
                    confidence_sum += p[ckey]
            distances[role] = numerator / denominator
        if edge_refine:
            for role, radius in (('jacket', 1.5), ('cuffs', 2.5)):
                distances[role] = _edge_refine(distances[role], grays[i], radius, edge_refine)
        # Protection is continuous geometry converted to a hard safe region.
        # Feathering exists exclusively on the editable skirt side.
        coat_margin = float(config.get('jacket_hem_margin_source_px', 2.25)) * scale
        coat = ((distances['jacket'] >= -coat_margin) & (alphas[i] > 0)).astype(np.uint8)
        extra = _extra_protection(source[i], alphas[i], distances, scale)
        safe = (coat == 0) & (extra == 0) & (alphas[i] > 0)
        editable = (distances['skirt'] > -2.) & safe
        inside_distance = cv2.distanceTransform(editable.astype(np.uint8), cv2.DIST_L2, 5)
        skirt = _step(0, max(feather_px, .1), inside_distance) * safe
        # Preserve subpixel temporal hull weights instead of rounding to PNG
        # eligibility; no outside feather may introduce coat RGB changes.
        skirt *= _step(-2., max(1., feather_px - 2), distances['skirt'])
        a, b, t = _key_pair(clip, n)
        hem = (a['inner_start_source_y'] * (1 - t) + b['inner_start_source_y'] * t) * scale + transform['translation'][1] - y0
        yy = np.arange(y1-y0, dtype=np.float32)[:, None]
        rgb = source[i].astype(np.float32) / 255
        value = rgb.max(axis=-1)
        inner = skirt * _step(hem - 3, hem + 7, yy) * _step(.012, .06, rgb[..., 2]-rgb[..., 1]) * (1-_step(.62, .83, value))
        old_skirt = np.asarray(Image.open(v2 / '裙子蒙版' / cid / f'frame_{n:06d}.png'))[y0:y1, x0:x1] / 255
        old_coat = np.asarray(Image.open(v2 / '上衣保护蒙版' / cid / f'frame_{n:06d}.png'))[y0:y1, x0:x1] > 0
        diag = {'frame': n, 'roi_xyxy': list(roi), 'no_keyframe_reset': True,
                'flow_scale': flow_scale, 'flow_refine': flow_refine, 'edge_refine': edge_refine,
                'flow_confidence_mean': float(confidence_sum[alphas[i]>.1].mean()/2) if (alphas[i]>.1).any() else 0.,
                'skirt_pixels_gt_05': int((skirt>.5).sum()), 'coat_pixels': int(coat.sum()),
                'coat_skirt_overlap': int(((coat>0)&(skirt>0)).sum()),
                'v2_coat_released_px': int((old_coat & (coat==0)).sum()),
                'v2_coat_added_px': int((~old_coat & (coat>0)).sum()),
                'v2_skirt_support_added_px': int(((old_skirt==0)&(skirt>0)).sum()),
                'feather_policy': 'Only inward on the skirt; RGB, alpha and frame geometry are untouched.'}
        assert diag['coat_skirt_overlap'] == 0
        path = cache / f'frame_{n:06d}.npz'
        np.savez(path, skirt=skirt.astype(np.float32), inner=inner.astype(np.float32),
                 protected_jacket=coat, extra_protection=extra, roi_xyxy=np.asarray(roi), frame=n)
        result.append(dict(frame=n, roi_xyxy=list(roi), skirt=skirt.astype(np.float32),
                           inner=inner.astype(np.float32), protected_jacket=coat,
                           extra_protection=extra, diagnostic=diag, cache_path=str(path)))
    manifest = {'algorithm_version': 3, 'clip_id': cid, 'frames': numbers,
                'source_config_sha256': _sha(config_path), 'source_metadata_sha256': _sha(metadata_path),
                'code_sha256': _sha(Path(__file__)), 'roi_xyxy': list(roi),
                'cuff_geometry_policy': 'Independent original-frame cuff profiles for LZ00931/LZ01491, affine transferred to each manual key quad then continuously interpolated.',
                'cuff_source_references': CUFF_REFERENCES.get(cid),
                'parameters': dict(flow_scale=flow_scale, flow_refine=flow_refine,
                                   edge_refine=edge_refine, inward_feather_px=feather_px),
                'keyframe_strategy': 'Continuous subpixel vertex interpolation; no recursive mask or resets.',
                'diagnostics': [row['diagnostic'] for row in result]}
    (cache / 'manifest.json').write_text(json.dumps(manifest, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')
    return result


def smooth_correction_deltas(rows: list[dict], deltas: list[np.ndarray],
                              backward_flows: list[np.ndarray], forward_flows: list[np.ndarray],
                              confidences: list[dict], strength: float = .2) -> list[np.ndarray]:
    """Blend RGB correction DELTAS along motion, never whole image colours.

    Inputs are ROI HxWx3 float deltas. Caller owns RGB conversion; output is
    exactly zero on coat/cuff/skin/boot protection and outside new skirt.
    A fixed source delta retains current-frame fold structure as the anchor.
    """
    result = []
    for i, delta in enumerate(deltas):
        numerator, denominator = delta.copy(), np.ones(delta.shape[:2], np.float32)
        if i > 0:
            weight = strength * confidences[i-1]['backward_confidence']
            numerator += _warp(deltas[i-1], backward_flows[i-1]) * weight[..., None]
            denominator += weight
        if i + 1 < len(deltas):
            weight = strength * confidences[i]['forward_confidence']
            numerator += _warp(deltas[i+1], forward_flows[i]) * weight[..., None]
            denominator += weight
        safe = ((rows[i]['skirt'] > 0) & (rows[i]['protected_jacket'] == 0) &
                (rows[i]['extra_protection'] == 0))
        result.append((numerator/denominator[..., None] * safe[..., None]).astype(np.float32))
    return result
