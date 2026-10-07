"""Sampled colour guidance from the original Liz four-view reference.

These are representative RGB anchors, not unique physical material colours.
They retain the reference's distinction between lavender hair, violet clothing,
white skirt folds, wine-brown gloves, and anatomically different boot colours.
No image is read, written, generated, or geometrically transformed here.

``reference_target_lab(label, L)`` returns target CIELAB a/b values only.
The caller owns the local masks, strength, outline protection, original L,
high-frequency detail, and pixel-identical alpha. See the accompanying JSON
for reference provenance, sampling rectangles, and interpretation limits.
"""

from __future__ import annotations

import numpy as np


PALETTE: dict[str, dict[str, tuple[int, int, int]]] = {
    "hair_crown": {
        "shadow": (120, 90, 170),
        "mid": (187, 143, 209),
        "highlight": (203, 164, 219),
    },
    "hair_mid": {
        "shadow": (142, 108, 189),
        "mid": (194, 151, 214),
        "highlight": (209, 174, 224),
    },
    "hair_tips": {
        "shadow": (154, 149, 194),
        "mid": (188, 186, 231),
        "highlight": (208, 203, 240),
    },
    "jacket": {
        "shadow": (49, 31, 94),
        "mid": (86, 50, 130),
        "highlight": (114, 63, 152),
    },
    "skirt": {
        "shadow": (222, 212, 229),
        "mid": (243, 236, 242),
        "highlight": (252, 249, 250),
    },
    "inner_skirt": {
        "shadow": (165, 157, 214),
        "mid": (188, 181, 227),
        "highlight": (230, 222, 236),
    },
    "cuffs": {
        "shadow": (232, 205, 237),
        "mid": (237, 214, 242),
        "highlight": (240, 217, 243),
    },
    "gloves": {
        "shadow": (56, 32, 39),
        "mid": (83, 49, 59),
        "highlight": (93, 56, 65),
    },
    "brown_boot": {
        "shadow": (50, 29, 24),
        "mid": (62, 37, 32),
        "highlight": (77, 51, 48),
    },
    "navy_boot": {
        "shadow": (33, 41, 68),
        "mid": (42, 52, 83),
        "highlight": (53, 63, 96),
    },
    "skin": {
        "shadow": (238, 192, 169),
        "mid": (253, 223, 205),
        "highlight": (254, 237, 223),
    },
    "metal": {
        "shadow": (163, 125, 87),
        "mid": (199, 161, 112),
        "highlight": (237, 223, 179),
    },
    "white_bow": {
        "shadow": (146, 128, 168),
        "mid": (204, 192, 216),
        "highlight": (237, 231, 242),
    },
}


def srgb_to_lab(rgb: np.ndarray) -> np.ndarray:
    """Convert [..., 3] sRGB values in [0, 255] to D65 CIELAB float64.

    The convention matches float OpenCV Lab: L in [0, 100], signed a/b.
    It does not use OpenCV's uint8 Lab encoding or treat gamma RGB as linear.
    """
    values = np.asarray(rgb, dtype=np.float64) / 255.0
    linear = np.where(
        values <= 0.04045,
        values / 12.92,
        ((values + 0.055) / 1.055) ** 2.4,
    )
    rgb_to_xyz = np.array(
        [
            [0.4124564, 0.3575761, 0.1804375],
            [0.2126729, 0.7151522, 0.0721750],
            [0.0193339, 0.1191920, 0.9503041],
        ],
        dtype=np.float64,
    )
    xyz = linear @ rgb_to_xyz.T
    normalised_xyz = xyz / np.array([0.95047, 1.0, 1.08883])
    delta = 6.0 / 29.0
    f = np.where(
        normalised_xyz > delta**3,
        np.cbrt(normalised_xyz),
        normalised_xyz / (3.0 * delta**2) + 4.0 / 29.0,
    )
    return np.stack(
        (116.0 * f[..., 1] - 16.0,
         500.0 * (f[..., 0] - f[..., 1]),
         200.0 * (f[..., 1] - f[..., 2])),
        axis=-1,
    )


def _material_lab_knots(material: str) -> np.ndarray:
    if material not in PALETTE:
        raise ValueError(f"Unknown reference material: {material!r}")
    colours = [PALETTE[material][tone] for tone in ("shadow", "mid", "highlight")]
    if material == "skirt":
        # Preserve the distinctly blue-purple dark underfolds, rather than
        # projecting the light skirt-face shadow colour into all dark folds.
        colours = [PALETTE["inner_skirt"]["shadow"],
                   PALETTE["inner_skirt"]["mid"], *colours]
    knots = srgb_to_lab(np.asarray(colours, dtype=np.float64))
    return knots[np.argsort(knots[:, 0], kind="stable")]


_LAB_KNOTS = {material: _material_lab_knots(material) for material in PALETTE}


def reference_target_lab(material: str, lightness_array: np.ndarray) -> np.ndarray:
    """Return interpolated target a/b as float32, with input shape + (2,).

    A HxW lightness array therefore returns HxWx2. L must follow the float
    CIELAB convention [0, 100]. Values outside this range are clamped; NaN and
    infinity are rejected. Between anchors, interpolation uses their actual
    reference Lab L. Outside the anchor range, the closest anchor is used.

    From L=93 to L=100, chroma smoothly approaches neutral white. Protecting
    L<=8 outlines is deliberately the caller's responsibility: this function
    does not modify or return L, alpha, or any pixels.
    """
    if material not in _LAB_KNOTS:
        raise ValueError(f"Unknown reference material: {material!r}")
    lightness = np.asarray(lightness_array, dtype=np.float64)
    if not np.all(np.isfinite(lightness)):
        raise ValueError("CIELAB lightness must contain only finite values")
    lightness = np.clip(lightness, 0.0, 100.0)
    knots = _LAB_KNOTS[material]
    a = np.interp(lightness, knots[:, 0], knots[:, 1])
    b = np.interp(lightness, knots[:, 0], knots[:, 2])
    white_progress = np.clip((lightness - 93.0) / 7.0, 0.0, 1.0)
    white_progress = white_progress**2 * (3.0 - 2.0 * white_progress)
    chroma_scale = 1.0 - white_progress
    return np.stack((a * chroma_scale, b * chroma_scale), axis=-1).astype(np.float32)
