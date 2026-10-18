"""Apply the sole independently verified v5 non-text layout change.

The function mutates only one matching native segment in the passed draft.
It does not read/write any project or copy media. Coordinates use Jianying's
normalized center translation, with positive y pointing upward.
"""
from __future__ import annotations

import math


SEGMENT_ID = "08DB6809-BC5A-417c-A7CB-748E7422E96C"
MATERIAL_ID = "972581B2-09DA-4e7e-8D77-4758063B60D1"
SCALE_FACTOR = 0.92
ORIGINAL_SCALE = 0.750088602928059
ORIGINAL_X = 0.263052208835341
ORIGINAL_Y = -0.067857142857143


def _walk(draft, path="main"):
    yield draft, path
    for i, material in enumerate(draft.get("materials", {}).get("drafts", [])):
        child = material.get("draft")
        if isinstance(child, dict):
            yield from _walk(child, f"{path}/materials/drafts/{i}/draft")


def patch_v5_layout(draft):
    """Shrink the v5 illustration by .92 while preserving top and center x."""
    matches = []
    for child, path in _walk(draft):
        for ti, track in enumerate(child.get("tracks", [])):
            for si, segment in enumerate(track.get("segments", [])):
                if segment.get("id") == SEGMENT_ID:
                    matches.append((child, segment, f"{path}/tracks/{ti}/segments/{si}"))
    if len(matches) != 1:
        raise ValueError(f"Expected exactly one v5 layout segment, found {len(matches)}")
    child, segment, path = matches[0]
    if segment.get("material_id") != MATERIAL_ID:
        raise ValueError("The known segment refers to an unexpected material")
    materials = [m for m in child["materials"]["videos"] if m.get("id") == MATERIAL_ID]
    if len(materials) != 1:
        raise ValueError("Expected one native image material")
    material = materials[0]
    canvas = child.get("canvas_config", draft["canvas_config"])
    canvas_w, canvas_h = float(canvas["width"]), float(canvas["height"])
    source_w, source_h = float(material["width"]), float(material["height"])
    if (canvas_w, canvas_h, source_w, source_h) != (1920.0, 1080.0, 2100.0, 1826.0):
        raise ValueError("Known canvas/source geometry changed; review v5 mapping")
    clip = segment["clip"]
    if clip.get("rotation", 0) != 0 or segment.get("common_keyframes"):
        raise ValueError("Unexpected rotation/keyframes on the v5 illustration")
    fit_height = min(canvas_h, canvas_w * source_h / source_w)
    new_scale = ORIGINAL_SCALE * SCALE_FACTOR
    old_display_height = fit_height * ORIGINAL_SCALE
    new_display_height = fit_height * new_scale
    new_y = ORIGINAL_Y + (old_display_height - new_display_height) / canvas_h

    def close(actual, expected):
        return math.isclose(float(actual), expected, abs_tol=1e-12, rel_tol=0)

    before = {"scale": dict(clip["scale"]), "transform": dict(clip["transform"])}
    if not close(clip["transform"]["x"], ORIGINAL_X):
        raise ValueError("Unexpected horizontal position on the v5 illustration")
    already = all(close(clip["scale"][axis], new_scale) for axis in ("x", "y")) and close(
        clip["transform"]["y"], new_y
    )
    if not already:
        if not (all(close(clip["scale"][axis], ORIGINAL_SCALE) for axis in ("x", "y"))
                and close(clip["transform"]["y"], ORIGINAL_Y)):
            raise ValueError("Illustration is neither the original nor verified v5 layout")
        clip["scale"]["x"] = new_scale
        clip["scale"]["y"] = new_scale
        clip["transform"]["y"] = new_y
    old_top = canvas_h / 2 - ORIGINAL_Y * canvas_h / 2 - old_display_height / 2
    new_top = canvas_h / 2 - new_y * canvas_h / 2 - new_display_height / 2
    assert math.isclose(old_top, new_top, abs_tol=1e-10)
    return {
        "segment_id": SEGMENT_ID,
        "material_id": MATERIAL_ID,
        "native_path": path,
        "already_applied": already,
        "before": before,
        "after": {"scale": dict(clip["scale"]), "transform": dict(clip["transform"])},
        "scale_factor": SCALE_FACTOR,
        "source_dimensions": [source_w, source_h],
        "fit_height_pixels": fit_height,
        "original_display_height_pixels": old_display_height,
        "new_display_height_pixels": new_display_height,
        "top_before_pixels": old_top,
        "top_after_pixels": new_top,
        "global_half_open_frames": [5557, 5831],
        "frame_rate": 30,
        "other_segments_modified": 0,
    }


apply_v5_layout = patch_v5_layout
