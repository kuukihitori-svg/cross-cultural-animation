"""Optional deep-leather RGB adapter for explicit, reviewed anatomical boots.

This module does not find materials or alter masks, alpha, poses, dimensions,
or lightness. The caller must explicitly enable it per unaccepted clip. Keep
the approved v4 / historical palette engines unchanged. Source L<=1.5 ink
stays black; shadows transition through 4; 18..25 exits to the frozen mapper.
"""
from collections.abc import Mapping

import cv2
import numpy as np

from colour_reference_palette import reference_target_lab, srgb_to_lab
from colour_full_palette import (
    LABELS, PROTECTION_THRESHOLDS, _lab_to_linear, _linear_to_uint8,
    _smoothstep, _validate_image, _weights,
)


def adapt_dark_leather(source_rgb: np.ndarray, base_rgb: np.ndarray,
                       alpha: np.ndarray,
                       material_masks: Mapping[str, np.ndarray]
                       ) -> tuple[np.ndarray, np.ndarray, dict]:
    """Return RGB, boot label updates and diagnostics without input mutation.

    Source RGB is before any grade; base RGB is the frozen two-stage result.
    Explicit skirt and all original-colour protection weights block this
    adapter. Brown/navy mean anatomical right/left, never screen order. Only
    the stronger boot support is selected where two boot weights overlap.
    Target a/b comes from the same four-view palette, retaining exact source
    Lab L; dark target chroma is fitted toward neutral to the source gamut.
    Original L retains fold/highlight/line geometry without retaining a wrong
    generated brown/blue shadow hue. No files or media are read/written here.
    """
    shape = _validate_image(source_rgb, alpha)
    _validate_image(base_rgb, alpha)
    if not isinstance(material_masks, Mapping):
        raise ValueError('Material masks must map explicit role names to arrays')
    boots = {role: _weights(material_masks.get(role, np.zeros(shape, np.float32)),
                            shape, role)
             for role in ('brown_boot', 'navy_boot')}
    blocked = alpha == 0
    for role, threshold in PROTECTION_THRESHOLDS.items():
        if role in material_masks:
            blocked |= _weights(material_masks[role], shape, role) > threshold
    if 'skirt' in material_masks:
        blocked |= _weights(material_masks['skirt'], shape, 'skirt') > 0
    support = {role: (weight > .06) & ~blocked for role, weight in boots.items()}
    support['brown_boot'] &= boots['brown_boot'] >= boots['navy_boot']
    support['navy_boot'] &= boots['navy_boot'] > boots['brown_boot']
    union = support['brown_boot'] | support['navy_boot']
    output, label_updates = base_rgb.copy(), np.zeros(shape, np.uint8)
    details = {}
    for role in ('brown_boot', 'navy_boot'):
        ys, xs = np.where(support[role])
        if not len(xs):
            details[role] = {'candidate_pixels': 0, 'changed_rgb_pixels': 0}
            continue
        sl = np.s_[int(ys.min()):int(ys.max())+1, int(xs.min()):int(xs.max())+1]
        source = source_rgb[sl]
        source_lab = cv2.cvtColor(source.astype(np.float32)/255, cv2.COLOR_RGB2LAB)
        lightness = source_lab[..., 0]
        strength = (boots[role][sl] * _smoothstep(1.5, 4., lightness) *
                    (1-_smoothstep(18., 25., lightness)))
        strength[~support[role][sl]] = 0
        active = strength > .01
        if not active.any():
            details[role] = {'candidate_pixels': 0, 'changed_rgb_pixels': 0}
            continue
        target = reference_target_lab(role, lightness)
        target *= np.minimum(1., lightness/12.)[..., None]
        # Fit target hue to low-L gamut by neutral-chroma compression. Restoring
        # source chroma instead would preserve the wrong generated boot colour.
        lo, hi = np.zeros(lightness.shape, np.float32), np.ones(lightness.shape, np.float32)
        fitted = source_lab.copy()
        for _ in range(18):
            factor = (lo+hi)*.5
            fitted[..., 1:] = target*factor[..., None]
            linear = _lab_to_linear(fitted)
            good = ((linear >= 0) & (linear <= 1)).all(axis=-1)
            lo = np.where(good, factor, lo)
            hi = np.where(good, hi, factor)
        base_lab = cv2.cvtColor(base_rgb[sl].astype(np.float32)/255, cv2.COLOR_RGB2LAB)
        fitted[..., 1:] = (base_lab[..., 1:]*(1-strength[..., None]) +
                          target*lo[..., None]*strength[..., None])
        converted = _linear_to_uint8(_lab_to_linear(fitted))
        output[sl][active] = converted[active]
        changed_local = np.any(output[sl] != base_rgb[sl], axis=-1)
        label_updates[sl][changed_local] = LABELS[role]
        details[role] = {'candidate_pixels': int(active.sum()),
                         'changed_rgb_pixels': int(changed_local.sum()),
                         'gamut_target_chroma_scale_min': float(lo[active].min())}
    changed = np.any(output != base_rgb, axis=-1)
    if np.any(changed & (~union | blocked)):
        raise RuntimeError('Deep-leather RGB changed outside an explicit eligible boot')
    error = np.abs(srgb_to_lab(output[changed])[:, 0] -
                   srgb_to_lab(source_rgb[changed])[:, 0])
    maximum = float(error.max()) if len(error) else 0.
    if maximum >= 2.:
        raise RuntimeError(f'Deep-leather source L error exceeded limit: {maximum}')
    label_updates[~np.any(output != source_rgb, axis=-1)] = 0
    return output, label_updates, {
        'enabled': True, 'method': 'explicit_boot_original_L_deep_reference_chroma',
        'changed_rgb_pixels': int(changed.sum()),
        'source_L_abs_max': maximum,
        'source_L_abs_mean': float(error.mean()) if len(error) else 0.,
        'shadow_L_transition': [1.5, 4.], 'exit_L_transition': [18., 25.],
        'materials': details, 'outside_eligible_boot_rgb_unchanged': True,
        'global_protected_rgb_unchanged': True,
        'skirt_rgb_unchanged': True, 'alpha_input_unchanged': True,
    }
