"""Pure RGB grading for explicit material masks in the full Liz library.

This module does not segment a character, infer anatomy, track a mask, resize a
frame, or read/write media.  Callers supply actual reviewed material masks in
the same pixel coordinate space as RGB/alpha.  Use the existing fixed export
transform outside this module.  Brown/navy boots describe the character's
right/left legs; they never describe screen-left/screen-right.

LZ001/LZ009/LZ014 were approved in v4.  Reuse their delivered RGBA files from
``校色样片/v4/人物透明序列`` byte-for-byte instead of grading those clips again.
The remaining clips need their own material boundaries; v1 pilot supports and
the pilot-only left/right boot-reacquisition heuristic do not generalise.
"""
from __future__ import annotations

from collections.abc import Mapping

import cv2
import numpy as np

from colour_reference_palette import reference_target_lab, srgb_to_lab
from skirt_fold_colour_v3 import whiten_fold_layers


CONFIRMED_V4_IDS = ("LZ001", "LZ009", "LZ014")
CONFIRMED_V4_RGBA_DIRECTORY = "校色样片/v4/人物透明序列"
MATERIALS = ("hair_crown", "hair_mid", "hair_tips", "jacket", "cuffs",
             "gloves", "brown_boot", "navy_boot")
# Preserve historical application-label identities, including skirt == 5.
LABELS = {"hair_crown": 1, "hair_mid": 2, "hair_tips": 3, "jacket": 4,
          "skirt": 5, "cuffs": 6, "gloves": 7, "brown_boot": 8,
          "navy_boot": 9}
STRENGTHS = {"hair_crown": .82, "hair_mid": .82, "hair_tips": .78,
             "jacket": .94, "cuffs": .78, "gloves": .94,
             "brown_boot": 1., "navy_boot": 1.}
PROTECTION_THRESHOLDS = {"protected_gold": .08, "protected_skin": .08,
                         "protected_face": .10, "protected_white_bow": .10,
                         "protected_eyes": .02, "protected_other": .02}
XYZ_TO_RGB = np.array([[3.2404542, -1.5371385, -.4985314],
                       [-.9692660, 1.8760108, .0415560],
                       [.0556434, -.2040259, 1.0572252]], dtype=np.float32)


def _smoothstep(lo: float, hi: float, values: np.ndarray) -> np.ndarray:
    t = np.clip((values - lo) / (hi - lo), 0, 1)
    return t * t * (3 - 2 * t)


def _weights(value: np.ndarray, shape: tuple[int, int], label: str) -> np.ndarray:
    """Accept explicit float weights 0..1 or delivered uint8 masks 0..255."""
    arr = np.asarray(value)
    if arr.shape != shape:
        raise ValueError(f"{label}: expected mask shape {shape}, got {arr.shape}")
    if arr.dtype == np.uint8:
        weights = arr.astype(np.float32)
        if arr.max(initial=0) > 1:
            weights /= 255
    elif arr.dtype == np.bool_ or np.issubdtype(arr.dtype, np.floating):
        weights = arr.astype(np.float32)
    else:
        raise ValueError(f"{label}: use bool, uint8 0..255, or float 0..1 weights")
    if not np.isfinite(weights).all() or np.any((weights < 0) | (weights > 1)):
        raise ValueError(f"{label}: mask weights must be finite and in 0..1")
    return weights


def _validate_image(rgb: np.ndarray, alpha: np.ndarray) -> tuple[int, int]:
    if rgb.dtype != np.uint8 or rgb.ndim != 3 or rgb.shape[-1] != 3:
        raise ValueError("RGB must be uint8 HxWx3; no colour-order conversion is implied")
    if alpha.dtype != np.uint8 or alpha.shape != rgb.shape[:2]:
        raise ValueError("Alpha must be unchanged uint8 HxW in the RGB coordinate space")
    if not all(rgb.shape[:2]):
        raise ValueError("An empty canvas is not a frame")
    return rgb.shape[:2]


def _lab_to_linear(lab: np.ndarray) -> np.ndarray:
    fy = (lab[..., 0] + 16) / 116
    f = np.stack((fy + lab[..., 1] / 500, fy, fy - lab[..., 2] / 200), axis=-1)
    delta = 6 / 29
    xyz = np.where(f > delta, f**3, 3 * delta**2 * (f - 4 / 29))
    xyz *= np.array([.95047, 1., 1.08883], dtype=np.float32)
    return xyz @ XYZ_TO_RGB.T


def _linear_to_uint8(linear: np.ndarray) -> np.ndarray:
    linear = np.clip(linear, 0, 1)
    gamma = np.where(linear <= .0031308, 12.92 * linear,
                     1.055 * np.power(linear, 1 / 2.4) - .055)
    return np.rint(np.clip(gamma, 0, 1) * 255).astype(np.uint8)


def grade_material_palette(rgb: np.ndarray, alpha: np.ndarray,
                           masks: Mapping[str, np.ndarray], *,
                           strengths: Mapping[str, float] | None = None,
                           skirt_eligible: np.ndarray | None = None,
                           protected: np.ndarray | None = None
                           ) -> tuple[np.ndarray, np.ndarray, dict]:
    """Return RGB, uint8 application labels, and diagnostics; mutate no inputs.

    Only MATERIALS entries are graded.  Missing material entries are empty.
    Optional protection entries use PROTECTION_THRESHOLDS.  Explicit ``skirt``
    or ``skirt_eligible`` protects all cloth weights > 0 from non-skirt grading;
    the skirt treatment belongs to ``whiten_fold_layers``, never this mapper.
    Caller-supplied ``protected`` is a hard exclusion wherever its weight > 0.

    Identical reference palette, fixed per-material strengths, original Lab L,
    chroma residual and gamut protection as the approved v1 non-skirt method.
    Overlapping explicit masks are normalised to a sum <= 1.  This prevents
    additive over-grading but does not establish correct material semantics.
    All masks must share RGB's coordinates, whether an entire canvas or a ROI.
    """
    shape = _validate_image(rgb, alpha)
    if not isinstance(masks, Mapping):
        raise ValueError("masks must map explicit material names to arrays")
    unknown = set(masks) - set(MATERIALS) - set(PROTECTION_THRESHOLDS) - {"skirt"}
    if unknown:
        raise ValueError(f"Unknown material/protection masks: {sorted(unknown)}")
    local_strengths = dict(STRENGTHS)
    if strengths is not None:
        if set(strengths) - set(MATERIALS):
            raise ValueError("Strengths may name only non-skirt MATERIALS")
        for name, value in strengths.items():
            if not np.isfinite(value) or not 0 <= value <= 1:
                raise ValueError(f"{name}: strength must be finite and in 0..1")
            local_strengths[name] = float(value)
    checked = {name: _weights(value, shape, name) for name, value in masks.items()}
    block = np.zeros(shape, bool)
    for name, threshold in PROTECTION_THRESHOLDS.items():
        if name in checked:
            block |= checked[name] > threshold
    if protected is not None:
        block |= _weights(protected, shape, "protected") > 0
    if "skirt" in checked:
        block |= checked["skirt"] > 0
    if skirt_eligible is not None:
        block |= _weights(skirt_eligible, shape, "skirt_eligible") > 0
    visible = alpha > 0
    output, labels = rgb.copy(), np.zeros(shape, np.uint8)
    candidate = np.zeros(shape, bool)
    for name in MATERIALS:
        if name in checked:
            candidate |= checked[name] >= .06
    candidate &= visible & ~block
    empty_stats = {"method": "explicit_material_reference_Lab_chroma_original_L",
                   "changed_rgb_pixels": 0, "lightness_abs_mean": 0.,
                   "lightness_abs_max": 0., "gamut_attenuated_pixels": 0,
                   "gamut_unresolved_preserved_pixels": 0,
                   "protected_colour_pixels": int(np.count_nonzero(block & visible)),
                   "transparent_rgb_unchanged": True, "outside_explicit_masks_rgb_unchanged": True,
                   "protected_rgb_unchanged": True, "alpha_input_unchanged": True,
                   "strengths": local_strengths, "material_correction": {}}
    if not candidate.any():
        return output, labels, empty_stats
    # Visible union preserves the approved method's chroma-detail context.
    ys, xs = np.where(visible)
    x0, y0, x1, y1 = int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1
    sl = np.s_[y0:y1, x0:x1]
    source = rgb[sl]
    lab = cv2.cvtColor(source.astype(np.float32) / 255, cv2.COLOR_RGB2LAB)
    L, ab = lab[..., 0], lab[..., 1:]
    residual = ab - cv2.GaussianBlur(ab, (0, 0), 1.2)
    weights = {name: checked[name][sl].copy() for name in MATERIALS if name in checked}
    for weight in weights.values():
        weight[weight < .06] = 0
        weight[block[sl] | ~visible[sl]] = 0
    summed = np.zeros(L.shape, np.float32)
    for weight in weights.values():
        summed += weight
    divisor = np.maximum(1., summed)
    delta, effective = np.zeros_like(ab), np.zeros_like(L)
    strongest, roi_labels = np.zeros_like(L), np.zeros(L.shape, np.uint8)
    details = {}
    for name in MATERIALS:
        if name not in weights:
            continue
        weight = weights[name] / divisor
        target = reference_target_lab(name, L) + .40 * residual
        difference = target - ab
        distance = np.linalg.norm(difference, axis=-1)
        weight *= local_strengths[name] * _smoothstep(2., 10., distance) * _smoothstep(8., 17., L)
        delta += difference * weight[..., None]
        effective += weight
        better = weight > strongest
        roi_labels[better] = LABELS[name]
        strongest[better] = weight[better]
        selected = weight > .1
        details[name] = {"effective_pixels_gt_01": int(selected.sum()),
                         "source_to_reference_ab_mean": float(distance[selected].mean()) if selected.any() else 0.}
    active = (effective > .02) & (np.linalg.norm(delta, axis=-1) > .3)
    altered = lab.copy()
    altered[..., 1:] += delta
    linear = _lab_to_linear(altered)
    attenuation = np.ones(L.shape, np.float32)
    bad = ((linear < -1e-5) | (linear > 1.00001)).any(axis=-1) & active
    attenuated_count = int(bad.sum())
    for _ in range(7):
        if not bad.any():
            break
        attenuation[bad] *= .65
        altered[..., 1:] = ab + delta * attenuation[..., None]
        linear = _lab_to_linear(altered)
        bad = ((linear < -1e-5) | (linear > 1.00001)).any(axis=-1) & active
    active[bad] = False
    converted = _linear_to_uint8(linear)
    output[sl][active] = converted[active]
    changed = np.any(output != rgb, axis=-1)
    if np.any(changed & (~candidate | block | ~visible)):
        raise RuntimeError("RGB outside explicit eligible materials changed")
    if changed.any():
        error = np.abs(srgb_to_lab(output[changed])[:, 0] - srgb_to_lab(rgb[changed])[:, 0])
        mean_error, max_error = float(error.mean()), float(error.max())
        if max_error > 2.0:
            raise RuntimeError(f"Original lightness preservation exceeded limit: {max_error}")
    else:
        mean_error = max_error = 0.
    roi_labels[~changed[sl]] = 0
    labels[sl] = roi_labels
    stats = dict(empty_stats, changed_rgb_pixels=int(changed.sum()),
                 lightness_abs_mean=mean_error, lightness_abs_max=max_error,
                 gamut_attenuated_pixels=attenuated_count,
                 gamut_unresolved_preserved_pixels=int(bad.sum()),
                 material_correction=details,
                 explicit_overlap_pixels_normalised=int((summed > 1).sum()))
    return output, labels, stats


def grade_frame_palette(rgb: np.ndarray, alpha: np.ndarray,
                        material_masks: Mapping[str, np.ndarray], *,
                        skirt_eligible: np.ndarray, skirt_inner: np.ndarray,
                        skirt_tone_range, skirt_protection: np.ndarray | None = None,
                        skirt_decoration_support: np.ndarray | None = None,
                        protected: np.ndarray | None = None,
                        strengths: Mapping[str, float] | None = None
                        ) -> tuple[np.ndarray, np.ndarray, dict]:
    """Apply explicit non-skirt palette masks and the frozen v3 fold treatment.

    ``skirt_protection`` blocks cloth grading only: jacket/cuffs/gloves/skin/
    boots may still be eligible for their appropriate non-skirt palette mask.
    ``protected`` blocks both stages.  ``skirt_tone_range`` is computed once per
    clip from reviewed source cloth and remains fixed for every frame.  Inputs
    are not mutated; caller must retain/reattach the original alpha bytes.
    """
    shape = _validate_image(rgb, alpha)
    eligible = _weights(skirt_eligible, shape, "skirt_eligible").copy()
    inner = _weights(skirt_inner, shape, "skirt_inner")
    eligible[alpha == 0] = 0
    if skirt_protection is not None:
        eligible[_weights(skirt_protection, shape, "skirt_protection") > 0] = 0
    if protected is not None:
        eligible[_weights(protected, shape, "protected") > 0] = 0
    inner = np.minimum(inner, eligible)
    colour_rgb, labels, colour_stats = grade_material_palette(
        rgb, alpha, material_masks, strengths=strengths,
        skirt_eligible=eligible, protected=protected)
    result, skirt_stats, _, _ = whiten_fold_layers(
        colour_rgb, alpha, eligible, inner, skirt_tone_range,
        decoration_support=skirt_decoration_support)
    skirt_guard = np.zeros(shape, dtype=bool)
    if skirt_protection is not None:
        skirt_guard = _weights(skirt_protection, shape, "skirt_protection") > 0
    if not np.array_equal(result[skirt_guard], colour_rgb[skirt_guard]):
        raise RuntimeError("White-skirt stage changed protected non-skirt RGB")
    global_guard = np.zeros(shape, dtype=bool)
    for name, threshold in PROTECTION_THRESHOLDS.items():
        if name in material_masks:
            global_guard |= _weights(material_masks[name], shape, name) > threshold
    if protected is not None:
        global_guard |= _weights(protected, shape, "protected") > 0
    if not np.array_equal(result[global_guard], rgb[global_guard]):
        raise RuntimeError("Protected original skin/face/bow/prop RGB changed")
    skirt_changed = np.any(result != colour_rgb, axis=-1)
    labels[skirt_changed] = LABELS["skirt"]
    labels[~np.any(result != rgb, axis=-1)] = 0
    if not np.array_equal(result[alpha == 0], rgb[alpha == 0]):
        raise RuntimeError("Transparent RGB changed")
    return result, labels, {"palette": colour_stats, "skirt": skirt_stats,
                            "skirt_edit_pixels": int(skirt_changed.sum()),
                            "changed_rgb_pixels": int(np.any(result != rgb, axis=-1).sum()),
                            "alpha_input_unchanged": True,
                            "skirt_stage_protected_rgb_identical": True,
                            "global_protected_original_rgb_identical": True,
                            "transparent_rgb_unchanged": True,
                            "no_geometry_or_timing_operation": True}
