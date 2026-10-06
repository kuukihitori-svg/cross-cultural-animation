#!/usr/bin/env python3
"""Visible skirt masks for the three approved white-skirt pilots.

``masks, state, diagnostic = make_skirt_masks(rgb, alpha, clip_id, frame, state)``
accepts the complete delivered RGB canvas and its unchanged alpha. Return masks
are float32 HxW weights. Only outer/inner are grading masks; the protection
masks are read-only. All expensive operations run inside a fixed skirt ROI.
No RGB, alpha, frame geometry or source image is modified by this module.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import cv2
import numpy as np

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_CONFIG = PROJECT_ROOT / '丽兹素材库' / '校色样片' / 'v2' / '裙子蒙版配置.json'
MASK_NAMES = ('skirt', 'outer', 'inner', 'gold_stripes', 'protected_skin',
              'protected_jacket', 'protected_gloves', 'protected_boots')
SUPPORTS = ('skirt', 'jacket_hem', 'cuffs', 'gloves', 'brown_boot', 'navy_boot')
_CONFIG: dict[str, Any] | None = None
_META: dict[str, dict[str, Any]] = {}
_ROIS: dict[str, tuple[int, int, int, int]] = {}


def load_config(path: str | Path = DEFAULT_CONFIG) -> dict[str, Any]:
    global _CONFIG
    _CONFIG = json.loads(Path(path).read_text(encoding='utf-8'))
    _ROIS.clear()
    return _CONFIG


def _metadata(clip_id: str) -> dict[str, Any]:
    if clip_id not in _META:
        p = PROJECT_ROOT / '丽兹素材库' / '人物透明序列' / clip_id / 'metadata.json'
        _META[clip_id] = json.loads(p.read_text(encoding='utf-8'))
    return _META[clip_id]


def _unit(x: np.ndarray) -> np.ndarray:
    return np.clip(x, 0, 1).astype(np.float32)


def _step(lo: float, hi: float, x: np.ndarray) -> np.ndarray:
    t = _unit((x - lo) / (hi - lo))
    return t * t * (3 - 2 * t)


def _expanded_skirt(polygon: list[list[float]], extension: float, waist_extension: float = 8.) -> np.ndarray:
    p = np.asarray(polygon, np.float32).copy()
    lo, hi = float(p[:, 1].min()), float(p[:, 1].max())
    # The v1 support stops near the front hem. Include the visible rear flips;
    # current alpha and material protections still cut out knees and boots.
    p[:, 1] += extension * np.clip((p[:, 1] - (lo + .65 * (hi - lo))) /
                                  max(.35 * (hi - lo), 1), 0, 1)
    # The original support starts below some tucked-in skirt fabric. Lift only
    # its two waist vertices; current jacket material protection defines the
    # actual hem and V-shaped waist point, never this broad support alone.
    p[p[:, 1] <= lo + 4, 1] -= waist_extension
    return p


def _roi(clip_id: str, cfg: dict[str, Any]) -> tuple[int, int, int, int]:
    if clip_id in _ROIS:
        return _ROIS[clip_id]
    t = _metadata(clip_id)['transform']
    s, tr = float(t['scale']), np.asarray(t['translation'], np.float32)
    extension = float(cfg['clips'][clip_id]['rear_hem_extension_source_px'])
    waist_extension = float(cfg['clips'][clip_id].get('waist_extension_source_px', 8.))
    pts = np.concatenate([_expanded_skirt(p, extension, waist_extension) * s + tr
                          for k in cfg['clips'][clip_id]['keyframes'].values()
                          for p in k['skirt']])
    margin = 18
    x0, y0 = np.floor(pts.min(axis=0)).astype(int) - margin
    x1, y1 = np.ceil(pts.max(axis=0)).astype(int) + margin + 1
    w, h = t['canvas_size']
    result = int(max(0, x0)), int(max(0, y0)), int(min(w, x1)), int(min(h, y1))
    _ROIS[clip_id] = result
    return result


def _manual(clip_id: str, frame: int, cfg: dict[str, Any],
            roi: tuple[int, int, int, int]) -> dict[str, np.ndarray]:
    clip = cfg['clips'][clip_id]
    keys = sorted(int(k) for k in clip['keyframes'])
    before = max((k for k in keys if k <= frame), default=keys[0])
    after = min((k for k in keys if k >= frame), default=keys[-1])
    blend = 0. if before == after else (frame - before) / (after - before)
    t = _metadata(clip_id)['transform']
    scale, translation = float(t['scale']), np.asarray(t['translation'], np.float32)
    offset = np.asarray(roi[:2], np.float32)
    shape = roi[3] - roi[1], roi[2] - roi[0]
    result = {}
    for role in SUPPORTS:
        if role == 'jacket_hem':
            left = np.asarray(clip['keyframes'][str(before)]['jacket_hem_polyline'], np.float32)
            right = np.asarray(clip['keyframes'][str(after)]['jacket_hem_polyline'], np.float32)
            points = left * (1 - blend) + right * blend
            points[:, 1] += float(cfg.get('jacket_hem_margin_source_px', 1.25))
            points = points * scale + translation - offset
            # Extend the two outer hem heights across this skirt ROI. There
            # can be no pixel-sized hue holes above the actual coat boundary.
            polygon = np.concatenate((np.asarray([[0, 0], [0, points[0, 1]]], np.float32),
                                      points, np.asarray([[shape[1] - 1, points[-1, 1]],
                                                          [shape[1] - 1, 0]], np.float32)))
            support = np.zeros(shape, np.float32)
            cv2.fillPoly(support, [np.rint(polygon).astype(np.int32)], 1.)
            result[role] = cv2.GaussianBlur(support, (0, 0), .55)
            continue
        left = clip['keyframes'][str(before)].get(role, [])
        right = clip['keyframes'][str(after)].get(role, [])
        support = np.zeros(shape, np.float32)
        # These pilot polygons have matching topology, so interpolate vertices
        # rather than fading between two silhouettes and losing skirt coverage.
        for i, p in enumerate(left):
            lp = np.asarray(p, np.float32)
            rp = np.asarray(right[i], np.float32) if i < len(right) else lp
            current = lp * (1 - blend) + rp * blend if rp.shape == lp.shape else lp
            if role == 'skirt':
                current = _expanded_skirt(current.tolist(), clip['rear_hem_extension_source_px'],
                                           clip.get('waist_extension_source_px', 8.))
            points = np.rint(current * scale + translation - offset).astype(np.int32)
            cv2.fillPoly(support, [points], 1.)
        if role == 'skirt':
            support = cv2.dilate(support, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (9, 9)))
        # Near-zero geometric feather; protects true cloth/material boundary.
        result[role] = cv2.GaussianBlur(support, (0, 0), .75)
    return result


def make_skirt_masks(rgb: np.ndarray, alpha: np.ndarray, clip_id: str,
                     frame: int, state: dict[str, Any] | None = None
                     ) -> tuple[dict[str, np.ndarray], dict[str, Any], dict[str, Any]]:
    """Return masks, consecutive-frame state, and JSON-serialisable diagnostics.

    Gold inside the skirt is eligible cloth; gold jacket buttons remain inside
    protected_jacket. Reset state for a new clip or nonconsecutive frame.
    """
    cfg = _CONFIG or load_config()
    if clip_id not in cfg['clips']:
        raise ValueError(f'No approved skirt pilot configuration for {clip_id}')
    if rgb.dtype != np.uint8 or rgb.ndim != 3 or rgb.shape[-1] != 3:
        raise ValueError('rgb must be uint8 HxWx3 in RGB order')
    expected = tuple(reversed(_metadata(clip_id)['transform']['canvas_size']))
    if rgb.shape[:2] != expected or alpha.shape != expected:
        raise ValueError(f'Expected unchanged full delivered canvas {expected}')
    roi = _roi(clip_id, cfg)
    x0, y0, x1, y1 = roi
    rgb_local = rgb[y0:y1, x0:x1]
    a = alpha[y0:y1, x0:x1].astype(np.float32)
    if a.max(initial=0) > 1:
        a /= 255
    a = _unit(a)
    regions = _manual(clip_id, int(frame), cfg, roi)
    work_size = max(1, (x1 - x0) // 4), max(1, (y1 - y0) // 4)
    gray = cv2.cvtColor(rgb_local, cv2.COLOR_RGB2GRAY)
    gray = cv2.resize((gray * a).astype(np.uint8), work_size, interpolation=cv2.INTER_AREA)
    continuous = bool(state and state.get('clip_id') == clip_id and
                      state.get('frame') == frame - 1 and tuple(state.get('roi', ())) == roi)
    mean_flow = 0.
    if continuous:
        flow = cv2.calcOpticalFlowFarneback(gray, state['gray'], None, .5, 3, 19, 3, 5, 1.2, 0)
        yy, xx = np.indices(gray.shape, dtype=np.float32)
        valid = cv2.resize(a, work_size, interpolation=cv2.INTER_AREA) > .2
        mean_flow = float(np.linalg.norm(flow, axis=-1)[valid].mean()) if valid.any() else 0.
        weight = .25 if str(frame) in cfg['clips'][clip_id]['keyframes'] else .70
        for role in SUPPORTS:
            warped = cv2.remap(state['regions'][role], xx + flow[..., 0], yy + flow[..., 1],
                               cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=0)
            warped = cv2.resize(warped, (x1 - x0, y1 - y0), interpolation=cv2.INTER_LINEAR)
            role_weight = 0. if role == 'jacket_hem' and str(frame) in cfg['clips'][clip_id]['keyframes'] else weight
            regions[role] = _unit(role_weight * warped + (1 - role_weight) * regions[role])
    hsv = cv2.cvtColor(rgb_local, cv2.COLOR_RGB2HSV).astype(np.float32)
    h, saturation, value = hsv[..., 0], hsv[..., 1] / 255, hsv[..., 2] / 255
    r, g, b = [rgb_local[..., i].astype(np.float32) / 255 for i in range(3)]
    foreground = (a > 0).astype(np.float32)
    boots = np.maximum(regions['brown_boot'], regions['navy_boot'])
    gloves = np.maximum(regions['gloves'], regions['cuffs'])
    # The v1 boot polygons start part-way through exposed knee. Extend their
    # skin search up by 28 source pixels, without altering the cloth support.
    scale = float(_metadata(clip_id)['transform']['scale'])
    radius = int(round(8 * scale))
    leg_search = cv2.dilate(boots, np.ones((1, radius * 2 + 1), np.uint8))
    extended_leg = leg_search.copy()
    shift = int(round(28 * scale))
    extended_leg[:-shift] = np.maximum(extended_leg[:-shift], leg_search[shift:])
    # Skin detection is limited to the actual hand/leg supports. The skirt's
    # warm gold is deliberately not subject to the v1 blanket skin/gold veto.
    warm_skin = (_step(.08, .16, r - g) * _step(.14, .25, r - b) *
                 _step(.05, .14, g - b) * _step(.40, .65, value))
    skin_support = np.maximum(extended_leg, gloves)
    seeds = (warm_skin > .55) & (skin_support > .3) & (a > .1)
    candidate = ((r - g > .025) & (r - b > .06) & (g - b > .015) &
                 (value > .20) & (skin_support > .15) & (a > 0)).astype(np.uint8)
    count, labels, stats, _ = cv2.connectedComponentsWithStats(candidate, 8)
    skin = np.zeros(a.shape, np.float32)
    for label in range(1, count):
        if stats[label, cv2.CC_STAT_AREA] >= 12 and np.count_nonzero(seeds & (labels == label)) >= 5:
            skin[labels == label] = 1.
    # A two-pixel margin preserves the skin's dark hand-drawn boundary too.
    skin = cv2.dilate(skin, np.ones((5, 5), np.uint8)) * foreground
    # A continuous manually traced coat hem protects every coat hue, seam,
    # highlight and button. No HSV classifier can punch white holes in it.
    jacket = (regions['jacket_hem'] > .02).astype(np.float32) * foreground
    protected_gloves = _unit(gloves) * foreground
    # Below the observed knee/boot transition include reflective boot strokes,
    # which are substantially brighter than the dark boot body. A current
    # per-column warm-knee end gives the transition; fallback is boot support
    # start plus 21 source pixels. Neither rule includes the lower rear cloth
    # between legs, because only the annotated two boot columns qualify.
    yy_boot = np.arange(y1 - y0, dtype=np.float32)[:, None]
    annotated_y = np.where(boots > .4, yy_boot, np.inf).min(axis=0)
    knee_y = np.where((skin > .65) & (extended_leg > .3), yy_boot, -1).max(axis=0)
    boot_start = np.where(knee_y >= 0, knee_y + 2, annotated_y + 21 * scale)
    lower_boot = (yy_boot >= boot_start[None, :]).astype(np.float32)
    body = 1 - _step(.35, .47, value)
    protected_boots = leg_search * np.maximum(body, lower_boot) * foreground
    # Dark seam/outline exclusions are material based, inside boot supports;
    # blue-purple inner skirt above them remains eligible visible cloth.
    protected_boots = _unit(protected_boots)
    protected = np.maximum.reduce((skin, jacket, protected_gloves, protected_boots))
    skirt = _unit(regions['skirt'] * (1 - protected)) * foreground
    # Retain near-black line art. This is independent of the RGB target curve.
    skirt *= _step(.045, .11, value)
    gold_score = (_step(.015, .065, r - b) * _step(.005, .055, g - b) *
                  _step(.24, .48, value))
    gold_stripes = _unit(gold_score * skirt)
    # Only the lower, visible, cool rear flips qualify for pale-purple inner.
    # Manual boot-top coordinates follow the moving front hem in each pose.
    clip = cfg['clips'][clip_id]
    keys = sorted(int(k) for k in clip['keyframes'])
    before = max((k for k in keys if k <= frame), default=keys[0])
    after = min((k for k in keys if k >= frame), default=keys[-1])
    blend = 0 if before == after else (frame - before) / (after - before)
    hem0 = float(clip['keyframes'][str(before)]['inner_start_source_y'])
    hem1 = float(clip['keyframes'][str(after)]['inner_start_source_y'])
    t = _metadata(clip_id)['transform']
    hem = (hem0 * (1 - blend) + hem1 * blend) * t['scale'] + t['translation'][1] - y0
    yy = np.arange(y1 - y0, dtype=np.float32)[:, None]
    cool = _step(.012, .06, b - g)
    inner = skirt * _step(hem - 3, hem + 7, yy) * cool * (1 - _step(.62, .83, value))
    inner *= 1 - gold_stripes
    inner = _unit(inner)
    outer = _unit(skirt - inner)
    local_masks = dict(skirt=skirt, outer=outer, inner=inner, gold_stripes=gold_stripes,
                       protected_skin=skin, protected_jacket=jacket,
                       protected_gloves=protected_gloves, protected_boots=protected_boots)
    masks = {}
    for role in MASK_NAMES:
        full = np.zeros(expected, np.float32)
        full[y0:y1, x0:x1] = local_masks[role]
        masks[role] = full
    next_state = {'clip_id': clip_id, 'frame': int(frame), 'roi': roi, 'gray': gray,
                  'regions': {role: cv2.resize(regions[role], work_size,
                                              interpolation=cv2.INTER_AREA) for role in SUPPORTS}}
    diagnostic = {'mask_algorithm_version': 2, 'clip_id': clip_id, 'frame': int(frame),
                  'roi_xyxy': list(roi), 'continuous_flow': continuous,
                  'mean_flow_quarter_roi_px': mean_flow,
                  'mask_pixels_gt_05': {role: int((m > .5).sum()) for role, m in local_masks.items()},
                  'protection_overlap_gt_05': int(((skirt > .5) & (protected > .5)).sum()),
                  'gold_policy': 'Visible skirt gold is eligible for whitening; jacket buttons protected.',
                  'coordinate_space': 'full_delivered_canvas',
                  'note': 'ROI support plus current material exclusions; masks change no pixels.'}
    return masks, next_state, diagnostic
