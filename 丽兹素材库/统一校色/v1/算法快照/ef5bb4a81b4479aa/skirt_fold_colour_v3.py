"""Deterministic white/lavender skirt colour with source crease preservation.

This module works on an RGB/alpha ROI and performs no file I/O. Callers provide
the reviewed cloth eligibility, inner-lining weights and fixed per-clip tone
anchors. Only eligible RGB changes; alpha and all other RGB remain unchanged.
"""
from __future__ import annotations

import cv2
import numpy as np


def smoothstep(lo: float, hi: float, x: np.ndarray) -> np.ndarray:
    t = np.clip((x - lo) / (hi - lo), 0, 1)
    return t * t * (3 - 2 * t)


def normalized_blur(L: np.ndarray, support: np.ndarray, sigma: float) -> np.ndarray:
    """Blur cloth with cloth only, excluding neighbouring protected materials."""
    den = cv2.GaussianBlur(support, (0, 0), sigma)
    return cv2.GaussianBlur(L * support, (0, 0), sigma) / np.maximum(den, 1e-6)


def _warm_gold(rgb: np.ndarray, region: np.ndarray) -> np.ndarray:
    """The fixed HSV rule used by the v2 delivery audit."""
    hsv = cv2.cvtColor(rgb, cv2.COLOR_RGB2HSV)
    return ((hsv[..., 0] >= 12) & (hsv[..., 0] <= 42)
            & (hsv[..., 1] / 255 > .14) & (hsv[..., 2] / 255 > .24) & region)


def whiten_fold_layers(rgb: np.ndarray, alpha: np.ndarray, eligible: np.ndarray,
                       inner: np.ndarray, tone_range, *, ridge_gain: float = .90,
                       max_line_drop: float = 25., decoration_radius: int = 3,
                       decoration_support: np.ndarray | None = None
                       ) -> tuple[np.ndarray, dict, np.ndarray, np.ndarray]:
    """Return ``rgb, diagnostics, ridge, erase`` without modifying any inputs.

    RGB is uint8 HxWx3; alpha has the same HxW shape. ``eligible`` and ``inner``
    are finite HxW weights in 0..1. ``tone_range`` contains fixed per-clip CIELAB
    L anchors, never per-frame percentiles. Optional float/binary decoration
    support contributes pixels > .35 to the observed gold core within eligible
    opaque cloth; cold vertical ink remains protected before dilation filling.

    ``ridge`` is the float crease residual in L units; ``erase`` is a uint8 0/1
    fill mask. No alpha, positions, dimensions, protected materials or files are
    changed. The output is checked against the fixed v2 warm-gold HSV rule.
    """
    if rgb.dtype != np.uint8 or rgb.ndim != 3 or rgb.shape[-1] != 3:
        raise ValueError("Expected uint8 HxWx3 RGB ROI")
    shape = rgb.shape[:2]
    if alpha.shape != shape:
        raise ValueError("Alpha shape must match the RGB ROI")
    for name, weights in (("eligible", eligible), ("inner", inner)):
        if weights.shape != shape or not np.isfinite(weights).all() or np.any((weights < 0) | (weights > 1)):
            raise ValueError(f"{name} must contain finite ROI weights in 0..1")
    if len(tone_range) != 2:
        raise ValueError("Expected two fixed per-clip tone anchors")
    lo, hi = (float(v) for v in tone_range)
    if not np.isfinite([lo, hi]).all() or hi <= lo:
        raise ValueError("Tone anchors must be finite and increasing")
    if not np.isfinite([ridge_gain, max_line_drop]).all() or ridge_gain < 0 or max_line_drop < 0:
        raise ValueError("Ridge gain and maximum line drop must be finite and nonnegative")
    if not isinstance(decoration_radius, int) or decoration_radius < 1:
        raise ValueError("Decoration radius must be a positive integer")

    alpha_before = alpha.copy()
    region = (eligible > 0) & (alpha > 0)
    L = cv2.cvtColor(rgb.astype(np.float32) / 255, cv2.COLOR_RGB2LAB)[..., 0]
    hsv = cv2.cvtColor(rgb, cv2.COLOR_RGB2HSV)
    h, s, v = hsv[..., 0], hsv[..., 1] / 255., hsv[..., 2] / 255.
    # Include pale gold missed by v2's saturation > .14 gate.
    observed_gold = ((h >= 12) & (h <= 42) & (s > .055) & (v > .24) & region)
    gold_core = observed_gold.copy()
    tracked_decoration = np.zeros(shape, bool)
    if decoration_support is not None:
        supplied = np.asarray(decoration_support)
        if supplied.shape != shape or not np.isfinite(supplied).all():
            raise ValueError("Decoration support must be a finite mask matching the RGB ROI")
        tracked_decoration = (supplied > .35) & region
        gold_core |= tracked_decoration
    diameter = decoration_radius * 2 + 1
    erase = cv2.dilate(gold_core.astype(np.uint8),
                       cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (diameter, diameter)))
    erase &= region.astype(np.uint8)
    support = region.astype(np.float32)
    # Preserve long cold source strokes even if a tracked decoration support
    # overlaps them. Observed gold itself can never qualify as protected ink.
    local = normalized_blur(L, support, 3.)
    cold_dark = np.maximum(local - L, 0)
    gx = cv2.Sobel(L, cv2.CV_32F, 1, 0, ksize=3)
    gy = cv2.Sobel(L, cv2.CV_32F, 0, 1, ksize=3)
    ex = cv2.GaussianBlur(gx * gx, (0, 0), 2.)
    ey = cv2.GaussianBlur(gy * gy, (0, 0), 2.)
    ink_seed = ((L < 55) & (cold_dark > 7) & (ex > 1.5 * ey)
                & ~observed_gold & region)
    long_ink = cv2.boxFilter(ink_seed.astype(np.float32), -1, (5, 31), normalize=True) > .12
    protected_ink = ink_seed & long_ink
    erase[protected_ink] = 0
    clean = cv2.inpaint(L, erase, decoration_radius, cv2.INPAINT_NS) if erase.any() else L.copy()
    if erase.any():
        # Feather only decoration filling, leaving source crease ink intact.
        fill_mix = cv2.GaussianBlur(erase.astype(np.float32), (0, 0), 1.1)
        smooth_fill = normalized_blur(clean, support, 1.4)
        fill_mix[protected_ink] = 0
        clean = clean * (1 - fill_mix) + smooth_fill * fill_mix
    blurred = [normalized_blur(clean, support, sigma) for sigma in (1.4, 3., 7.)]
    dark = np.maximum.reduce([np.maximum(blurred[0] - clean, 0),
                              .95 * np.maximum(blurred[1] - clean, 0),
                              .70 * np.maximum(blurred[2] - clean, 0)])
    # No source L<52 gate: intermediate gray and wider creases also survive.
    ridge = dark * smoothstep(1.2, 4., dark)
    ridge[erase > 0] = 0
    ridge[~region] = 0
    tone = np.clip((clean - lo) / max(hi - lo, 1), 0, 1)
    outer_L = 86.143236 + (98.173035 - 86.143236) * np.power(tone, .90)
    inner_L = 67.252839 + (89.450042 - 67.252839) * np.power(tone, .90)
    ratio = np.clip(inner / np.maximum(eligible, 1e-6), 0, 1)
    broad_L = outer_L * (1 - ratio) + inner_L * ratio
    target_L = broad_L - np.minimum(ridge_gain * ridge, max_line_drop)
    # Dark outer creases use lavender ink, independently of blue inner lining.
    knots = np.array([55., 75., 86.143236, 94.079563, 98.173035], np.float32)
    outer_a = np.interp(target_L, knots, [9., 8., 6.498031, 3.398951, 1.167739])
    outer_b = np.interp(target_L, knots, [-12., -10., -7.116291, -2.059808, -.126796])
    inner_knots = [67.252839, 75.628104, 89.450042]
    inner_a = np.interp(target_L, inner_knots, [14.934269, 11.68328, 5.225715])
    inner_b = np.interp(target_L, inner_knots, [-27.95668, -22.097485, -5.850355])
    ab = np.stack((outer_a * (1 - ratio) + inner_a * ratio,
                   outer_b * (1 - ratio) + inner_b * ratio), axis=-1)
    lab = np.concatenate((np.clip(target_L, 25, 99)[..., None], ab), axis=-1).astype(np.float32)
    converted = np.rint(np.clip(cv2.cvtColor(lab, cv2.COLOR_LAB2RGB), 0, 1) * 255).astype(np.uint8)
    blend = np.clip(eligible / .22, 0, 1)
    blend[gold_core] = 1
    revised = np.rint(rgb * (1 - blend[..., None]) + converted * blend[..., None]).astype(np.uint8)
    result = rgb.copy()
    result[region] = revised[region]
    # Fully recolour any warm boundary remnant before enforcing the audit rule.
    remnants = _warm_gold(result, region)
    result[remnants] = converted[remnants]
    remaining_gold = _warm_gold(result, region)
    if remaining_gold.any():
        raise RuntimeError("Warm gold remains in eligible cloth after recolouring")
    if not np.array_equal(result[alpha == 0], rgb[alpha == 0]):
        raise RuntimeError("Transparent RGB changed")
    if not np.array_equal(result[~region], rgb[~region]):
        raise RuntimeError("RGB outside eligible cloth changed")
    if not np.array_equal(alpha, alpha_before):
        raise RuntimeError("Alpha input changed")
    diagnostics = {
        "method": "fixed_clip_tone_multiscale_cold_fold_residual_with_vertical_ink_guard",
        "gold_core_pixels": int(gold_core.sum()),
        "observed_gold_core_pixels": int(observed_gold.sum()),
        "decoration_support_pixels": int(tracked_decoration.sum()),
        "decoration_support_threshold": .35,
        "erase_pixels": int(erase.sum()),
        "protected_vertical_ink_pixels": int(protected_ink.sum()),
        "warm_boundary_remnant_recoloured_pixels": int(remnants.sum()),
        "remaining_warm_gold_pixels": int(remaining_gold.sum()),
        "warm_gold_rule": {"hue_inclusive": [12, 42], "saturation_gt": .14, "value_gt": .24},
        "ridge_pixels_gt_5": int((ridge > 5).sum()),
        "source_L_range": [lo, hi],
        "tone_power": .90,
        "ridge_sigmas": [1.4, 3., 7.],
        "ridge_scale_weights": [1., .95, .70],
        "ridge_soft_gate": [1.2, 4.],
        "ridge_gain": float(ridge_gain),
        "max_line_drop": float(max_line_drop),
        "decoration_radius": decoration_radius,
        "fill_smoothing_sigma": 1.4,
        "fill_feather_sigma": 1.1,
        "vertical_ink_guard": {"source_L_lt": 55, "negative_residual_gt": 7,
                               "gradient_energy_x_to_y_gt": 1.5, "density_window_xy": [5, 31],
                               "density_gt": .12},
        "alpha_unchanged": True,
        "transparent_rgb_unchanged": True,
        "outside_eligible_rgb_unchanged": True,
    }
    return result, diagnostics, ridge, erase
