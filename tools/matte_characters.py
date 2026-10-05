#!/usr/bin/env python3
"""Every-frame anime character extraction and a single transform per clip.

The original RGB values are retained; only alpha and geometric resampling change.
No inpainting, anatomy completion, frame synthesis, or per-frame scale adjustment.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import re
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import onnxruntime as ort
from PIL import Image, ImageDraw, ImageOps
from scipy import ndimage

VERSION = 4
MODEL_MD5 = "6f184e756bb3bd901c8849220a83e38e"
UPSTREAM = [
    "https://github.com/danielgatis/rembg/blob/main/rembg/sessions/dis_anime.py",
    "https://github.com/danielgatis/rembg/blob/main/rembg/sessions/base.py",
]
PROP_CLIPS = {"LZ027", "LZ028", "LZ029", "LZ032"}
PROP_VERSION = 2
REFINEMENT_VERSION = 1


def save_json(path: Path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + ".tmp")
    temp.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(temp, path)


def parse_ids(values):
    if not values:
        return None
    result = set()
    for value in values:
        for item in value.split(","):
            item = item.strip().upper()
            match = re.fullmatch(r"LZ(\d+)-LZ(\d+)", item)
            if match:
                result.update(f"LZ{i:03d}" for i in range(int(match[1]), int(match[2]) + 1))
            elif re.fullmatch(r"LZ\d+", item):
                result.add(f"LZ{int(item[2:]):03d}")
            else:
                raise ValueError(f"Invalid clip ID: {item}")
    return result


def session(model: Path, device: str):
    opts = ort.SessionOptions()
    opts.enable_mem_pattern = False
    opts.execution_mode = ort.ExecutionMode.ORT_SEQUENTIAL
    opts.intra_op_num_threads = max(1, min(4, os.cpu_count() or 1))
    opts.log_severity_level = 3
    if device == "cpu":
        providers = ["CPUExecutionProvider"]
    else:
        providers = [("DmlExecutionProvider", {"device_id": int(device)}), "CPUExecutionProvider"]
    sess = ort.InferenceSession(str(model), sess_options=opts, providers=providers)
    if device != "cpu" and "DmlExecutionProvider" not in sess.get_providers():
        raise RuntimeError("DirectML requested but provider unavailable; refusing unnoticed CPU fallback")
    return sess


def input_tensor(rgb: Image.Image):
    # Exact rembg isnet-anime official preprocessing: square Lanczos resize,
    # RGB / maximum pixel value, mean subtraction, std=(1,1,1).
    array = np.asarray(rgb.convert("RGB").resize((1024, 1024), Image.Resampling.LANCZOS), dtype=np.float32)
    array /= max(float(array.max()), 1e-6)
    array -= np.array([0.485, 0.456, 0.406], dtype=np.float32)
    return np.ascontiguousarray(array.transpose(2, 0, 1)[None])


def predict(sess, rgb):
    pred = sess.run(None, {sess.get_inputs()[0].name: input_tensor(rgb)})[0][0, 0]
    lo, hi = float(pred.min()), float(pred.max())
    if hi - lo < 1e-7:
        raise RuntimeError("Model produced constant segmentation")
    pred = np.clip((pred - lo) / (hi - lo), 0, 1)
    mask = Image.fromarray((pred * 255).astype(np.uint8)).resize(rgb.size, Image.Resampling.LANCZOS)
    return clean_mask(np.array(mask))


def clean_mask(alpha):
    # Reject isolated watermark/background components without stripping loose
    # strands close to the character. Small disconnected limbs are preserved
    # inside/near the main silhouette's bbox.
    alpha = alpha.copy()
    labels, count = ndimage.label(alpha >= 32)
    if not count:
        return np.zeros_like(alpha)
    sizes = np.bincount(labels.ravel())
    sizes[0] = 0
    main = int(sizes.argmax())
    positions = ndimage.find_objects(labels)
    sy, sx = positions[main - 1]
    margin = max(6, round(min(alpha.shape) * .018))
    area_threshold = max(6, alpha.size * .000025)
    keep = [main]
    for number, box in enumerate(positions, start=1):
        if number == main or box is None or sizes[number] < area_threshold:
            continue
        yy, xx = box
        if xx.start < sx.stop + margin and xx.stop > sx.start - margin and yy.start < sy.stop + margin and yy.stop > sy.start - margin:
            keep.append(number)
    retained = np.isin(labels, keep)
    support = ndimage.binary_dilation(retained, iterations=2)
    alpha[~support] = 0
    alpha[alpha < 3] = 0
    alpha[alpha > 252] = 255
    alpha = opaque_core(alpha)
    return alpha


def opaque_core(alpha):
    # Only interior pixels already classified foreground are made opaque.
    # No hole fill: spaces between body and arms/legs remain transparent.
    core = ndimage.binary_erosion(alpha >= 128, iterations=3)
    alpha[core] = 255
    return alpha


def cyan_mesh_alpha(rgb):
    """Preserve observed cyan mesh prop, including its disconnected hover phase.

    Only used on manually identified prop clips. Hair, white dress, and neutral
    background do not meet both cyan chroma differences; small blue eyes and
    boot highlights are excluded by area and upper-frame position.
    """
    array = np.asarray(rgb.convert("RGB"), dtype=np.float32)
    r, g, b = array[:, :, 0], array[:, :, 1], array[:, :, 2]
    strength = np.clip(np.minimum((b - r - 10) / 18, (g - r - 4) / 10), 0, 1)
    strength[g < 75] = 0
    strength[round(rgb.height * .66):] = 0
    labels, count = ndimage.label(strength >= .5)
    sizes = np.bincount(labels.ravel())
    sizes[0] = 0
    boxes = ndimage.find_objects(labels)
    main_components = []
    for number, box in enumerate(boxes, start=1):
        if box is None or sizes[number] < 400:
            continue
        yy, xx = box
        if (xx.stop - xx.start >= 35 and yy.stop - yy.start >= 25) or (yy.start == 0 and xx.stop - xx.start >= 25 and sizes[number] >= 100):
            main_components.append(number)
    if not main_components:
        return np.zeros((rgb.height, rgb.width), dtype=np.uint8)
    # Attach only small cyan line islands adjacent to the large mesh, excluding
    # blue eyes and skirt highlights elsewhere in the picture.
    selected = list(main_components)
    for number, box in enumerate(boxes, start=1):
        if box is None or sizes[number] < 10 or number in selected:
            continue
        yy, xx = box
        for main in main_components:
            my, mx = boxes[main - 1]
            if xx.start <= mx.stop + 8 and xx.stop >= mx.start - 8 and yy.start <= my.stop + 8 and yy.stop >= my.start - 8:
                selected.append(number)
                break
    support = ndimage.binary_dilation(np.isin(labels, selected), iterations=2)
    strength[~support] = 0
    return (strength * 255).astype(np.uint8)


def coloured_mesh_props_alpha(rgb, ident, frame_number=None):
    prop = cyan_mesh_alpha(rgb)
    array = np.asarray(rgb.convert("RGB"), dtype=np.float32)
    r, g, b = array[:, :, 0], array[:, :, 1], array[:, :, 2]
    # Retain shaded blue wire pixels inside an already observed cap extent.
    # Their G-R difference may be near zero although B-R remains clearly blue.
    seed_labels, _ = ndimage.label(prop >= 64)
    seed_sizes = np.bincount(seed_labels.ravel()); seed_sizes[0] = 0
    region_support = np.zeros(prop.shape, dtype=bool)
    for number, box in enumerate(ndimage.find_objects(seed_labels), start=1):
        if box is not None and seed_sizes[number] >= 100:
            yy, xx = box
            region_support[yy.start:yy.stop, xx.start:xx.stop] = True
    loose_blue = np.clip((b - r - 17) / 14, 0, 1)
    loose_blue[(g - r < -5) | ~region_support] = 0
    prop = np.maximum(prop, (loose_blue * 255).astype(np.uint8))
    if ident != "LZ027":
        return prop
    # This reviewed clip contains separate cyan, purple and pink caps at the
    # sides. Select compact saturated components there, not the tall character.
    chroma = array.max(axis=2) - array.min(axis=2)
    strength = np.clip((chroma - 18) / 16, 0, 1)
    strength[round(rgb.height * .66):] = 0
    labels, count = ndimage.label(strength >= .5)
    sizes = np.bincount(labels.ravel()); sizes[0] = 0
    boxes = ndimage.find_objects(labels)
    selected = []
    for number, box in enumerate(boxes, start=1):
        if box is None or sizes[number] < 400:
            continue
        yy, xx = box
        centre_x = (xx.start + xx.stop) / 2
        if (centre_x < rgb.width * .42 or centre_x > rgb.width * .60) and xx.stop - xx.start >= 35 and 25 <= yy.stop - yy.start <= rgb.height * .24:
            selected.append(number)
    if selected:
        support = ndimage.binary_dilation(np.isin(labels, selected), iterations=2)
        strength[~support] = 0
        prop = np.maximum(prop, (strength * 255).astype(np.uint8))
    if frame_number is not None and frame_number >= 110 and rgb.size == (1280, 720):
        # The right purple cap briefly joins the fingers (reviewed frames
        # 114-118), so whole-image component sizing would classify it as part
        # of the tall body. Restrict observed blue/purple wire colours to the
        # reviewed cap region during the final four-cap presentation phase.
        region = np.zeros(prop.shape, dtype=bool)
        region[100:310, 806:970] = True
        region &= (b - r >= 8) & (b - g >= 14)
        observed_wire = (np.clip((chroma - 18) / 16, 0, 1) * 255).astype(np.uint8)
        observed_wire[~region] = 0
        prop = np.maximum(prop, observed_wire)
    return prop


def refine_model_alpha(rgb, alpha, ident=None, frame_number=None):
    """Remove detached watermark and only exterior-connected background holes."""
    alpha = alpha.copy()
    array = np.asarray(rgb.convert("RGB"), dtype=np.float32)
    labels, count = ndimage.label(alpha >= 32)
    sizes = np.bincount(labels.ravel()); sizes[0] = 0
    main = int(sizes.argmax()) if count else 0
    watermark_pixels = 0
    minimum_watermark_area = 8 if ident == "LZ019" else 100
    for number, box in enumerate(ndimage.find_objects(labels), start=1):
        if box is None or number == main or not minimum_watermark_area <= sizes[number] <= alpha.size * .015:
            continue
        yy, xx = box
        if xx.start < rgb.width * .79 or yy.start < rgb.height * .87:
            continue
        pixels = array[labels == number]
        colour = np.median(pixels, axis=0)
        if colour.mean() >= 205 and colour.max() - colour.min() <= 30:
            support = ndimage.binary_dilation(labels == number, iterations=2)
            remove = support & ((labels == 0) | (labels == number))
            watermark_pixels += int((alpha[remove] >= 32).sum())
            alpha[remove] = 0
    border = np.concatenate((array[:5].reshape(-1, 3), array[-5:].reshape(-1, 3),
                             array[:, :5].reshape(-1, 3), array[:, -5:].reshape(-1, 3)))
    background = np.median(border, axis=0)
    r, g, b = array[:, :, 0], array[:, :, 1], array[:, :, 2]
    matches = (np.max(np.abs(array - background), axis=2) <= 14) & (np.abs((b - r) - (background[2] - background[0])) <= 6) & (np.abs((r - g) - (background[0] - background[1])) <= 5)
    bg_labels, _ = ndimage.label(matches)
    bg_sizes = np.bincount(bg_labels.ravel()); bg_sizes[0] = 0
    seed_ids = np.unique(bg_labels[(alpha < 4) & matches])
    selected = [int(number) for number in seed_ids if number and bg_sizes[number] >= alpha.size * .01]
    exterior = np.isin(bg_labels, selected) if selected else np.zeros(alpha.shape, dtype=bool)
    holes_removed = int(((alpha >= 64) & exterior).sum())
    alpha[exterior] = 0
    gap_pixels, gap_fringe_pixels = 0, 0
    if ident == "LZ021" and frame_number is not None and frame_number <= 10 and rgb.size == (1280, 720):
        # The reviewed curtsy has an enclosed neutral backlight patch between
        # sleeves and skirt. Track the face to locate the gap as she rises.
        # Select only source colour components containing actual gap seeds,
        # rather than removing matching fabric elsewhere in the figure.
        warm = (r - g >= 10) & (r - b >= 12) & (r >= 110) & (g >= 75) & (alpha >= 128)
        warm[360:] = False
        face_labels, face_count = ndimage.label(warm)
        face_sizes = np.bincount(face_labels.ravel()); face_sizes[0] = 0
        if face_count and face_sizes.max() >= 80:
            face_box = ndimage.find_objects(face_labels)[int(face_sizes.argmax()) - 1]
            face_bottom = face_box[0].stop
            clear = np.zeros(alpha.shape, dtype=bool)
            for seed_x, x0, x1 in ((550, 470, 610), (750, 695, 820)):
                region = np.zeros(alpha.shape, dtype=bool)
                region[face_bottom + 60:face_bottom + 166, x0:x1] = True
                neutral = region & (array.min(axis=2) >= 185) & (array.max(axis=2) - array.min(axis=2) <= 26)
                gap_labels, _ = ndimage.label(neutral)
                gap_sizes = np.bincount(gap_labels.ravel())
                seed_id = int(gap_labels[face_bottom + 140, seed_x])
                if seed_id and gap_sizes[seed_id] >= 500:
                    clear |= gap_labels == seed_id
            fringe = ndimage.binary_dilation(clear, iterations=1) & ~clear & (array.min(axis=2) >= 165) & (array.max(axis=2) - array.min(axis=2) <= 32)
            gap_pixels = int(((alpha >= 32) & clear).sum())
            gap_fringe_pixels = int(((alpha > 64) & fringe).sum())
            alpha[clear] = 0
            alpha[fringe] = np.minimum(alpha[fringe], 64)
    attached_watermark_pixels = 0
    if ident == "LZ035" and rgb.size == (1280, 720):
        # This manually reviewed logo touches the brown boot in source frames
        # 1-10. Keep real brown shoe pixels; delete only neutral logo pixels in
        # its fixed source rectangle. Do not reconstruct source-occluded parts.
        roi = np.zeros(alpha.shape, dtype=bool)
        roi[628:692, 1026:1160] = True
        neutral_logo = roi & (array.min(axis=2) >= 115) & (array.max(axis=2) - array.min(axis=2) <= 26)
        attached_watermark_pixels = int(((alpha >= 32) & neutral_logo).sum())
        alpha[neutral_logo] = 0
    return alpha, {"watermark_removed_pixels": watermark_pixels,
                   "enclosed_arm_gap_removed_pixels": gap_pixels,
                   "enclosed_arm_gap_softened_fringe_pixels": gap_fringe_pixels,
                   "attached_watermark_removed_pixels": attached_watermark_pixels,
                   "exterior_background_removed_pixels": holes_removed,
                   "background_colour_reference": [round(float(x), 2) for x in background]}


def preserve_mesh_prop(rgb, model_alpha, ident=None, frame_number=None):
    """Supplement mesh and clear matching background holes away from the head.

    Head protection is deliberately conservative: grey-looking hair highlights
    should remain when the cap is worn. Border background colour is only used
    inside the observed cyan cap bounds, never on the dress or whole character.
    """
    prop = coloured_mesh_props_alpha(rgb, ident, frame_number)
    result = np.maximum(model_alpha, prop)
    box = mask_record(prop, 1, None)["bbox"]
    info = {"prop_cyan_pixels": int((prop >= 64).sum()),
            "prop_alpha_supplement_pixels": int(((result - model_alpha) >= 64).sum()),
            "prop_bbox": box, "prop_background_holes_cleared_pixels": 0,
            "prop_head_protection_bbox": None}
    if box is None:
        return result, prop, info
    array = np.asarray(rgb.convert("RGB"), dtype=np.float32)
    r, g, b = array[:, :, 0], array[:, :, 1], array[:, :, 2]
    border = np.concatenate((array[:5].reshape(-1, 3), array[-5:].reshape(-1, 3),
                             array[:, :5].reshape(-1, 3), array[:, -5:].reshape(-1, 3)))
    background = np.median(border, axis=0)
    matches_background = np.max(np.abs(array - background), axis=2) <= 14
    warm = (r - g >= 10) & (r - b >= 12) & (r >= 110) & (g >= 75) & (model_alpha >= 128)
    warm[round(rgb.height * .55):] = False
    labels, count = ndimage.label(warm)
    sizes = np.bincount(labels.ravel())
    sizes[0] = 0
    protection = np.zeros_like(warm)
    if count and sizes.max() >= 80:
        face_component = int(sizes.argmax())
        yy, xx = ndimage.find_objects(labels)[face_component - 1]
        fw, fh = xx.stop - xx.start, yy.stop - yy.start
        x0, x1 = max(0, int(xx.start - fw * .85)), min(rgb.width, int(xx.stop + fw * .85))
        y0, y1 = max(0, int(yy.start - fh * .75)), min(rgb.height, int(yy.stop + fh * .35))
        centre_x = (xx.start + xx.stop) / 2
        narrow_x0, narrow_x1 = max(0, int(centre_x - fw * .35)), min(rgb.width, int(centre_x + fw * .35))
        head_candidates = (model_alpha >= 128) & ~matches_background & (prop < 16)
        px0, py0, px1, py1 = box
        head_candidates[py0:py1, px0:px1] = False
        head_colour = head_candidates[y0:yy.stop, narrow_x0:narrow_x1]
        head_ys = np.where(head_colour)[0]
        if len(head_ys):
            y0 = max(y0, y0 + int(head_ys.min()) - max(6, round(fh * .15)))
        protection[y0:y1, x0:x1] = True
        info["prop_head_protection_bbox"] = [x0, y0, x1, y1]
    else:
        # No reliable face: avoid any subtraction, still retain the cap pixels.
        info["prop_hole_cleanup_skipped"] = "no reliable face/head protection"
        return result, prop, info
    candidate = np.zeros_like(warm)
    prop_labels, _ = ndimage.label(prop >= 64)
    prop_sizes = np.bincount(prop_labels.ravel()); prop_sizes[0] = 0
    regions = []
    for number, region in enumerate(ndimage.find_objects(prop_labels), start=1):
        if region is None or prop_sizes[number] < 100:
            continue
        yy, xx = region
        candidate[yy.start:yy.stop, xx.start:xx.stop] = True
        regions.append([xx.start, yy.start, xx.stop, yy.stop])
    info["prop_regions"] = regions
    clear = candidate & matches_background & ~protection & (prop < 16)
    info["prop_background_holes_cleared_pixels"] = int(((result >= 64) & clear).sum())
    result[clear] = 0
    info["prop_background_colour_reference"] = [round(float(x), 2) for x in background]
    return result, prop, info


def mask_record(alpha, number, time_sec):
    solid = alpha >= 64
    ys, xs = np.where(solid)
    bbox = [int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1] if len(xs) else None
    height, width = alpha.shape
    edges = []
    if np.any(solid[:, :2]): edges.append("left")
    if np.any(solid[:, -2:]): edges.append("right")
    if np.any(solid[:2]): edges.append("top")
    if np.any(solid[-2:]): edges.append("bottom")
    return {"frame": number, "time_sec": time_sec, "bbox": bbox,
            "alpha_area_sum": round(float(alpha.sum()) / 255, 2),
            "solid_area": int(solid.sum()), "source_edge_touch": edges,
            "flags": (["empty_mask"] if bbox is None else []) + (["source_may_be_cropped"] if edges else [])}


def transformation(records, size, target_height, reference_frame=None):
    width, height = size if isinstance(size, (list, tuple)) else (size, size)
    boxes = np.asarray([r["bbox"] for r in records if r["bbox"]], dtype=np.float64)
    if not len(boxes):
        raise RuntimeError("Every frame has an empty mask")
    union = [int(boxes[:, 0].min()), int(boxes[:, 1].min()), int(boxes[:, 2].max()), int(boxes[:, 3].max())]
    median_height = float(np.median(boxes[:, 3] - boxes[:, 1]))
    reference = next((record for record in records if record["frame"] == reference_frame), None) if reference_frame else None
    if reference_frame and (reference is None or reference["bbox"] is None):
        raise ValueError(f"Normalization reference frame {reference_frame} has no valid bbox")
    reference_bbox = reference["bbox"] if reference else None
    reference_height = float(reference_bbox[3] - reference_bbox[1]) if reference_bbox else median_height
    desired_scale = target_height / reference_height
    # Symmetric usable canvas with 44 px edge space; fixed bottom baseline.
    margin, baseline = 44, height - 44
    union_width, union_height = union[2] - union[0], union[3] - union[1]
    scale = desired_scale
    required = [math.ceil(union_width * scale + 2 * margin), math.ceil(union_height * scale + 2 * margin)]
    if required[0] > width or required[1] > height:
        raise ValueError(f"Common canvas {width}x{height} is too small; needs >= {required[0]}x{required[1]} preserving upright 840px. Enlarge the common canvas for all clips.")
    tx = width / 2 - (union[0] + union[2]) / 2 * scale
    ty = baseline - union[3] * scale
    return {"canvas_size": [width, height], "target_character_height": target_height,
            "median_source_character_height": median_height, "union_bbox": union,
            "reference_frame": reference_frame, "reference_bbox": reference_bbox,
            "reference_source_height": reference_height,
            "reference_method": "manually reviewed upright head-to-foot reference frame" if reference_frame else "median silhouette height fallback, not a confirmed upright body reference",
            "actual_reference_height_pixels": reference_height * scale,
            "scale": scale, "translation": [tx, ty], "bottom_baseline": baseline,
            "scale_reduced_to_fit": False, "minimum_required_canvas_size": required,
            "alignment": "one union-centre/bottom affine transform for all source frames",
            "height_variation_ratio": float((boxes[:, 3] - boxes[:, 1]).max() / max(1, (boxes[:, 3] - boxes[:, 1]).min()))}


def normalized_rgba(rgb, alpha, transform):
    array = np.dstack((np.asarray(rgb.convert("RGB")), alpha))
    rgba = Image.fromarray(array, "RGBA")
    width, height = transform["canvas_size"]
    scale = transform["scale"]
    tx, ty = transform["translation"]
    # Pillow RGBA geometric transform handles premultiplied alpha internally.
    return rgba.transform((width, height), Image.Transform.AFFINE,
                          (1 / scale, 0, -tx / scale, 0, 1 / scale, -ty / scale),
                          Image.Resampling.BICUBIC, fillcolor=(0, 0, 0, 0))


def checkerboard(size=1024, height=None):
    width, height = size if isinstance(size, (list, tuple)) else (size, height or size)
    yy, xx = np.indices((height, width))
    tone = np.where((yy // 32 + xx // 32) % 2, 205, 238).astype(np.uint8)
    return Image.fromarray(np.repeat(tone[..., None], 3, axis=2), "RGB")


def composite(rgba):
    bg = checkerboard(rgba.size)
    bg.paste(rgba, (0, 0), rgba.getchannel("A"))
    return bg


def write_normalized_frame(root, ident, item, transform):
    number = item["frame"]
    directory = root / "人物透明序列" / ident
    cache = root / ".cache" / "alpha" / ident
    result = {}
    with Image.open(root / item["path"]) as opened, Image.open(cache / f"frame_{number:06d}.png") as mask:
        rgb = opened.convert("RGB")
        alpha = opaque_core(np.array(mask))
        alpha, refinement = refine_model_alpha(rgb, alpha, ident, item["frame"])
        if ident in PROP_CLIPS:
            alpha, prop, info = preserve_mesh_prop(rgb, alpha, ident, item["frame"])
            prop_dest = root / "道具透明序列" / ident / f"frame_{number:06d}.png"
            prop_dest.parent.mkdir(parents=True, exist_ok=True)
            normalized_rgba(rgb, prop, transform).save(prop_dest, compress_level=4)
            result["prop_transparent_path"] = prop_dest.relative_to(root).as_posix()
        rgba = normalized_rgba(rgb, alpha, transform)
        output = directory / f"frame_{number:06d}.png"
        temp = output.with_suffix(".tmp.png")
        rgba.save(temp, compress_level=4)
        os.replace(temp, output)
    result["transparent_path"] = output.relative_to(root).as_posix()
    return result


def concat_timing(clip, directory, frame_names, dest, root=None):
    lines = ["ffconcat version 1.0"]
    times = [item.get("time_sec") for item in clip["frames"]]
    fallback = 1 / (clip.get("nominal_fps") or 24)
    import av
    source_path = root / clip["original_path"] if root is not None and (root / clip["original_path"]).is_file() else clip["source_path"]
    with av.open(source_path) as container:
        timing_rate = float(container.streams.video[0].base_rate or 60)
    for i, filename in enumerate(frame_names):
        path = (directory / filename).resolve().as_posix().replace("'", "'\\''")
        duration = (times[i + 1] - times[i]) if i + 1 < len(times) and times[i + 1] is not None and times[i] is not None else (clip["frames"][i].get("duration_sec") or fallback)
        lines.extend([f"file '{path}'", f"option framerate {timing_rate:.9f}", f"duration {max(.001, duration):.9f}"])
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text("\n".join(lines) + "\n", encoding="utf-8")


def tail_rate(clip):
    # Image demuxers use 1 ms for each packet. Give the encoder a nominal
    # rate that restores the source's final displayed frame duration while
    # passthrough mode still preserves every frame's explicit PTS.
    last_time = clip["frames"][-1].get("time_sec")
    stream_end = clip.get("stream_duration_sec")
    tail = (stream_end - last_time) if stream_end is not None and last_time is not None else None
    if tail is None or tail <= 0 or tail > .25:
        tail = clip["frames"][-1].get("duration_sec") or 1 / 24
    return 1 / max(.001, tail), tail


def make_alpha_webm(root, clip, dest):
    import imageio_ffmpeg
    ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
    source = root / "人物透明序列" / clip["id"]
    with Image.open(source / "frame_000001.png") as opened:
        canvas_width, canvas_height = opened.size
    concat = root / ".cache" / "alpha" / clip["id"] / "timing.ffconcat"
    concat_timing(clip, source, [f"frame_{i:06d}.png" for i in range(1, clip["frame_count"] + 1)], concat, root)
    dest.parent.mkdir(parents=True, exist_ok=True)
    temp = dest.with_name(dest.stem + ".tmp.webm")
    command = [ffmpeg, "-hide_banner", "-loglevel", "error", "-y", "-safe", "0", "-f", "concat", "-i", str(concat),
               "-an", "-c:v", "libvpx-vp9", "-pix_fmt", "yuva420p", "-crf", "18", "-b:v", "0",
               "-deadline", "good", "-cpu-used", "5", "-row-mt", "1", "-threads", "4",
               "-auto-alt-ref", "0", "-fps_mode", "passthrough", "-enc_time_base", "1/1000",
               "-metadata:s:v:0", "alpha_mode=1", str(temp)]
    done = subprocess.run(command, capture_output=True)
    if done.returncode:
        raise RuntimeError(f"Transparent VP9 encoding failed: {done.stderr.decode(errors='replace')}")
    # Explicit libvpx decoder is needed: ffmpeg's native vp9 decoder ignores alpha.
    checked = subprocess.run([ffmpeg, "-hide_banner", "-loglevel", "error", "-c:v", "libvpx-vp9", "-i", str(temp),
                              "-frames:v", "1", "-pix_fmt", "rgba", "-f", "rawvideo", "pipe:1"], capture_output=True)
    if checked.returncode or len(checked.stdout) != canvas_width * canvas_height * 4:
        raise RuntimeError(f"Transparent WebM alpha validation decode failed: {checked.stderr.decode(errors='replace')}")
    alpha = np.frombuffer(checked.stdout, dtype=np.uint8).reshape((canvas_height, canvas_width, 4))[:, :, 3]
    with Image.open(source / "frame_000001.png") as original:
        expected_alpha = np.asarray(original.getchannel("A"))
    interior = ndimage.binary_erosion(expected_alpha >= 240, iterations=3)
    exterior = ndimage.binary_erosion(expected_alpha == 0, iterations=3)
    if not interior.any() or not exterior.any() or float(np.median(alpha[interior])) < 245 or float(np.median(alpha[exterior])) > 3:
        raise RuntimeError("Transparent WebM did not retain transparent exterior and opaque character")
    import av
    with av.open(temp) as container:
        output_times = [float(frame.pts * frame.time_base) for frame in container.decode(video=0)]
        output_duration = container.duration / 1000000 if container.duration is not None else None
    if len(output_times) != clip["frame_count"]:
        raise RuntimeError(f"Transparent WebM frame count {len(output_times)} differs from source {clip['frame_count']}")
    source_times = [frame.get("time_sec") for frame in clip["frames"]]
    max_error = max(abs(a - b) for a, b in zip(output_times, source_times) if b is not None)
    if max_error > .0011:
        raise RuntimeError(f"Transparent WebM PTS differs from source by {max_error:.6f}s")
    os.replace(temp, dest)
    return {"alpha_verified": True, "alpha_decoder": "ffmpeg libvpx-vp9",
            "transparent_exterior_median": float(np.median(alpha[exterior])),
            "opaque_interior_median": float(np.median(alpha[interior])),
            "pixel_format": "yuva420p", "time_base": "1/1000", "decoded_frame_count": len(output_times),
            "max_source_pts_error_sec": max_error, "output_duration_sec": output_duration,
            "timing": "source per-frame PTS quantized to WebM millisecond timebase"}


def make_preview(root, clip, dest):
    import imageio_ffmpeg
    ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
    source = root / "人物透明序列" / clip["id"]
    with Image.open(source / "frame_000001.png") as first:
        preview_width = 512
        preview_height = max(2, round(preview_width * first.height / first.width / 2) * 2)
    cache = root / ".cache" / "preview" / clip["id"]
    cache.mkdir(parents=True, exist_ok=True)
    def write_frame(number):
        with Image.open(source / f"frame_{number:06d}.png") as rgba:
            thumb = ImageOps.contain(rgba, (preview_width, preview_height), Image.Resampling.LANCZOS)
            bg = checkerboard((preview_width, preview_height))
            bg.paste(thumb, ((preview_width - thumb.width) // 2, (preview_height - thumb.height) // 2), thumb.getchannel("A"))
            bg.save(cache / f"frame_{number:06d}.jpg", quality=92)
    with ThreadPoolExecutor(max_workers=4) as pool:
        list(pool.map(write_frame, range(1, clip["frame_count"] + 1)))
    concat = cache / "timing.ffconcat"
    concat_timing(clip, cache, [f"frame_{i:06d}.jpg" for i in range(1, clip["frame_count"] + 1)], concat, root)
    dest.parent.mkdir(parents=True, exist_ok=True)
    done = subprocess.run([ffmpeg, "-hide_banner", "-loglevel", "error", "-y", "-safe", "0", "-f", "concat", "-i", str(concat),
                           "-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", "23", "-pix_fmt", "yuv420p",
                           "-fps_mode", "passthrough", "-enc_time_base", "1/1000", "-movflags", "+faststart", str(dest)], capture_output=True)
    if done.returncode:
        raise RuntimeError(f"Checkerboard preview encoding failed: {done.stderr.decode(errors='replace')}")
    return [preview_width, preview_height]


def write_prop_metadata(root, clip, character_meta):
    ident = clip["id"]
    if ident not in PROP_CLIPS:
        return None
    directory = root / "道具透明序列" / ident
    frames = []
    for record in character_meta["frames"]:
        path = directory / f"frame_{record['frame']:06d}.png"
        with Image.open(path) as rgba:
            if rgba.mode != "RGBA" or list(rgba.size) != character_meta["transform"]["canvas_size"]:
                raise ValueError(f"Prop layer {path} mode/canvas mismatch")
            alpha = np.asarray(rgba.getchannel("A"))
            frames.append({"frame": record["frame"], "time_sec": record["time_sec"],
                           "path": path.relative_to(root).as_posix(), "alpha_bbox": rgba.getchannel("A").getbbox(),
                           "alpha_area_sum": round(float(alpha.sum()) / 255, 2),
                           "fully_transparent": not bool(alpha.any())})
    value = {"version": 1, "clip_id": ident, "status": "complete", "mask_version": PROP_VERSION,
             "source_sha256": clip["sha256"], "source_name": clip["source_name"],
             "frame_count": clip["frame_count"], "fps": clip["fps"], "pixel_mode": "RGBA",
             "canvas_size": character_meta["transform"]["canvas_size"], "transform": character_meta["transform"],
             "character_metadata": f"人物透明序列/{ident}/metadata.json",
             "character_completed_at": character_meta["completed_at"],
             "visible_props_only": True, "occluded_parts_reconstructed": False,
             "alpha_method": character_meta["prop_method"],
             "no_prop_frames_are_present_and_transparent": True,
             "timing": "One frame per source decoded frame; PTS/time_sec exactly matches the character sequence.",
             "source_crop_frames": character_meta["source_crop_frames"], "frames": frames}
    save_json(directory / "metadata.json", value)
    return value


def benchmark(model, frame, devices, out):
    with Image.open(frame) as image:
        rgb = image.convert("RGB")
    results = []
    for device in devices:
        start = time.perf_counter()
        try:
            sess = session(model, device)
            load_seconds = time.perf_counter() - start
            timings, alpha = [], None
            for _ in range(3):
                start = time.perf_counter()
                alpha = predict(sess, rgb)
                timings.append(time.perf_counter() - start)
            folder = out / f"device_{device}"
            folder.mkdir(parents=True, exist_ok=True)
            Image.fromarray(alpha).save(folder / "mask.png")
            rgba = rgb.copy().convert("RGBA")
            rgba.putalpha(Image.fromarray(alpha))
            rgba.save(folder / "rgba.png")
            composite(rgba.resize((1024, 1024), Image.Resampling.LANCZOS)).save(folder / "checkerboard.png")
            results.append({"device": device, "providers": sess.get_providers(), "load_seconds": load_seconds,
                            "inference_seconds": timings, "bbox": mask_record(alpha, 1, 0)["bbox"]})
            print(json.dumps(results[-1]), flush=True)
            del sess
        except Exception as exc:
            results.append({"device": device, "error": f"{type(exc).__name__}: {exc}"})
            print(json.dumps(results[-1]), flush=True)
    save_json(out / "benchmark.json", results)


def process_clip(root, clip, sess, model_md5, device, canvas, height, force=False, reference_frame=None, mask_only=False):
    ident = clip["id"]
    directory = root / "人物透明序列" / ident
    cache = root / ".cache" / "alpha" / ident
    metadata_path = directory / "metadata.json"
    if metadata_path.exists() and not force:
        previous = json.loads(metadata_path.read_text(encoding="utf-8"))
        expected = clip["frame_count"]
        if mask_only and previous.get("source_sha256") == clip["sha256"] and all((cache / f"frame_{i:06d}.png").is_file() for i in range(1, expected + 1)):
            print(f"SKIP MASK {ident} cache complete", flush=True)
            return previous
        if previous.get("version") == VERSION and previous.get("background_refinement_version") == REFINEMENT_VERSION and previous.get("transform", {}).get("canvas_size") == list(canvas) and previous.get("transform", {}).get("reference_frame") == reference_frame and (ident not in PROP_CLIPS or previous.get("prop_mask_version") == PROP_VERSION) and (ident != "LZ019" or previous.get("source_watermark_external_fragment_cleanup_version") == 1) and (ident != "LZ021" or previous.get("localized_arm_gap_cleanup_version") == 1) and (ident != "LZ027" or previous.get("purple_cap_attachment_fix_version") == 1) and (ident != "LZ035" or previous.get("attached_watermark_cleanup_version") == 2) and previous.get("status") == "complete" and previous.get("source_sha256") == clip["sha256"] and previous.get("frame_count") == expected and (root / "人物透明视频" / f"{ident}.webm").is_file() and all((directory / f"frame_{i:06d}.png").is_file() for i in range(1, expected + 1)):
            print(f"SKIP {ident} already complete", flush=True)
            return previous
    directory.mkdir(parents=True, exist_ok=True)
    cache.mkdir(parents=True, exist_ok=True)
    result = {"version": VERSION, "clip_id": ident, "status": "processing", "source_sha256": clip["sha256"],
              "source_name": clip["source_name"], "frame_count": clip["frame_count"], "fps": clip["fps"],
              "model": "isnet-anime", "model_md5": model_md5, "official_model_md5": MODEL_MD5,
              "model_sources": UPSTREAM, "provider": device, "no_generated_pixels": True,
              "alpha_method": "independent inference every source frame; nearby components retained; 3-pixel eroded foreground core opaque; no hole filling or temporal interpolation",
              "review_status": "automated_checks_complete_manual_QA_pending", "frames": []}
    save_json(metadata_path, result)
    try:
        records, cached = [], 0
        hashes = {}
        for item in clip["frames"]:
            number = item["frame"]
            mask_path = cache / f"frame_{number:06d}.png"
            with Image.open(root / item["path"]) as opened:
                rgb = opened.convert("RGB")
                digest = hashlib.sha256(np.asarray(rgb).tobytes()).digest()
                if mask_path.exists() and (not force or sess is None):
                    with Image.open(mask_path) as existing:
                        alpha = np.array(existing)
                    if alpha.shape != (rgb.height, rgb.width):
                        raise RuntimeError(f"Mismatched cached mask dimensions at frame {number}")
                    alpha = opaque_core(alpha)
                    cached += 1
                elif digest in hashes:
                    with Image.open(hashes[digest]) as existing:
                        alpha = np.array(existing)
                    Image.fromarray(alpha).save(mask_path, compress_level=2)
                else:
                    alpha = predict(sess, rgb)
                    temp = mask_path.with_suffix(".tmp.png")
                    Image.fromarray(alpha).save(temp, compress_level=2)
                    os.replace(temp, mask_path)
                hashes[digest] = mask_path
            alpha, refinement = refine_model_alpha(rgb, alpha, ident, number)
            record = mask_record(alpha, number, item.get("time_sec"))
            record.update(refinement)
            if ident in PROP_CLIPS:
                alpha, prop, info = preserve_mesh_prop(rgb, alpha, ident, number)
                record.update(info)
                changed = mask_record(alpha, number, item.get("time_sec"))
                record.update(changed)
            record["source_frame_path"] = item["path"]
            records.append(record)
            if number % 30 == 0:
                print(f"MASK {ident} {number}/{clip['frame_count']}", flush=True)
        if mask_only:
            result.update({"status": "mask_complete", "frames": records,
                           "processed_frame_count": len(records), "mask_cache_ready": True,
                           "source_crop_frames": [r["frame"] for r in records if r["source_edge_touch"]],
                           "anomaly_frames": [r["frame"] for r in records if r["flags"]]})
            save_json(metadata_path, result)
            print(f"MASK DONE {ident}: {len(records)} source frames", flush=True)
            return result
        transform = transformation(records, canvas, height, reference_frame)
        areas = np.array([r["solid_area"] for r in records], dtype=float)
        median_area = float(np.median(areas))
        for record in records:
            if record["solid_area"] < median_area * .45:
                record["flags"].append("low_area_vs_clip_median")
            if record["solid_area"] > median_area * 2:
                record["flags"].append("high_area_vs_clip_median")
        with ThreadPoolExecutor(max_workers=4) as pool:
            jobs = pool.map(lambda item: write_normalized_frame(root, ident, item, transform), clip["frames"])
            for number, written in enumerate(jobs, start=1):
                records[number - 1].update(written)
                if number % 60 == 0:
                    print(f"NORMALIZE {ident} {number}/{clip['frame_count']}", flush=True)
        result.update({"frames": records, "transform": transform, "processed_frame_count": len(records),
                       "background_refinement_version": REFINEMENT_VERSION,
                       "watermark_removed_frames": [r["frame"] for r in records if r.get("watermark_removed_pixels", 0) or r.get("attached_watermark_removed_pixels", 0)],
                       "background_refinement_method": "Detached bright low-chroma components in reviewed lower-right watermark ROI removed; only source-border-colour connected to definite exterior background is cleared; no hole filling or anatomy reconstruction.",
                       "source_crop_frames": [r["frame"] for r in records if r["source_edge_touch"]],
                       "anomaly_frames": [r["frame"] for r in records if r["flags"]],
                       "cache_reused_frames": cached, "png_pixel_mode": "RGBA",
                       "timing_note": "Each PNG corresponds to one decoded frame; use original per-frame timestamps for exact VFR timing."})
        if ident == "LZ035":
            result.update({"attached_watermark_cleanup_version": 2,
                           "source_watermark_occlusion_frames": result["watermark_removed_frames"],
                           "unrecoverable_source_occlusion": True,
                           "quality_notes": ["第1–16帧原片水印或文字残片与后靴相接；仅清除已核验固定区域的中性灰白水印像素，保留棕色靴子可见部分，水印遮挡的原像素未重建。"],
                           "attached_watermark_cleanup_source_roi": [1026, 628, 1160, 692]})
        if ident == "LZ019":
            result.update({"source_watermark_external_fragment_cleanup_version": 1,
                           "source_watermark_occlusion_frames": list(range(1, 10)),
                           "source_watermark_overlay_preserved_on_character": True,
                           "unrecoverable_source_occlusion": True,
                           "quality_notes": ["第1–9帧源水印‘即’字直接覆盖蓝靴鞋面；保留被遮挡的源鞋面像素，仅去掉两靴间可分离的外部灰白碎片，未强删鞋面文字或补画靴子；受限用于深色背景全身合成。"]})
        if ident == "LZ021":
            result.update({"localized_arm_gap_cleanup_version": 1,
                           "localized_arm_gap_removed_frames": [r["frame"] for r in records if r.get("enclosed_arm_gap_removed_pixels", 0)],
                           "localized_arm_gap_cleanup_note": "Only reviewed initial curtsy frames 1-10: neutral source backlight components in face-tracked arm/skirt gaps cleared; one-pixel neutral fringe softened; original hair curls and skirt texture retained."})
        if ident in PROP_CLIPS:
            result.update({"prop_mask_version": PROP_VERSION,
                           "prop_method": "manually identified open mesh caps; cyan pixels supplemented, plus reviewed purple/pink side caps in LZ027; no generated pixels; same fixed transform as character",
                           "prop_alpha_supplement_frames": [r["frame"] for r in records if r.get("prop_alpha_supplement_pixels", 0) > 0],
                           "prop_layer_note": "Separate layer is coloured mesh lines only; grey open spaces remain transparent.",
                           "prop_hole_cleanup_note": "Only background-colour pixels within cap bbox and away from face/head protection are cleared; source head pixels retained when wearing the cap."})
        if ident == "LZ027":
            result.update({"purple_cap_attachment_fix_version": 1,
                           "purple_cap_attachment_note": "The observed right purple mesh is retained in reviewed final presentation region, including frames 114-118 where it touches the fingers and joins the character component."})
        sample_numbers = sorted(set([1, max(1, clip["frame_count"] // 2), clip["frame_count"]]))
        samples = []
        for number in sample_numbers:
            path = root / "人物预览" / "样张" / f"{ident}_{number:06d}.jpg"
            path.parent.mkdir(parents=True, exist_ok=True)
            with Image.open(directory / f"frame_{number:06d}.png") as rgba:
                composite(rgba).save(path, quality=92)
            samples.append(path.relative_to(root).as_posix())
        preview = root / "人物预览" / f"{ident}_checkerboard.mp4"
        webm = root / "人物透明视频" / f"{ident}.webm"
        print(f"ENCODE {ident} transparent VP9", flush=True)
        webm_validation = make_alpha_webm(root, clip, webm)
        preview_size = make_preview(root, clip, preview)
        result.update({"status": "complete", "checkerboard_preview": preview.relative_to(root).as_posix(),
                       "transparent_video": webm.relative_to(root).as_posix(), "webm_validation": webm_validation,
                       "checkerboard_preview_size": preview_size,
                       "qa_samples": samples, "completed_at": datetime.now(timezone.utc).isoformat(timespec="seconds")})
        save_json(metadata_path, result)
        if ident in PROP_CLIPS:
            write_prop_metadata(root, clip, result)
        print(f"DONE {ident}: {len(records)} RGBA frames; scale {transform['scale']:.4f}", flush=True)
        return result
    except BaseException as exc:
        result.update({"status": "error", "error": f"{type(exc).__name__}: {exc}"})
        save_json(metadata_path, result)
        raise


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path("丽兹素材库"))
    parser.add_argument("--manifest", type=Path)
    parser.add_argument("--model", type=Path, default=Path.home() / ".u2net" / "isnet-anime.onnx")
    parser.add_argument("--device", default="0", help="DirectML adapter number or cpu")
    parser.add_argument("--ids", nargs="+")
    parser.add_argument("--canvas", default="1792x1216", help="Common WIDTHxHEIGHT canvas; never reduce upright scale per clip")
    parser.add_argument("--height", type=int, default=840)
    parser.add_argument("--force", action="store_true")
    parser.add_argument("--mask-only", action="store_true", help="Cache every frame alpha without final normalization/export")
    parser.add_argument("--cached-only", action="store_true", help="Only export clips whose alpha cache is complete; never infer or wait for pending clips")
    parser.add_argument("--references", type=Path, help="JSON mapping clip IDs to manually reviewed upright reference frame integers")
    parser.add_argument("--benchmark-frame", type=Path)
    parser.add_argument("--benchmark-devices", nargs="+", default=["0", "1"])
    args = parser.parse_args()
    canvas_match = re.fullmatch(r"(\d+)[xX](\d+)", str(args.canvas))
    if not canvas_match:
        parser.error("--canvas must be WIDTHxHEIGHT, e.g. 1792x1216")
    args.canvas = tuple(map(int, canvas_match.groups()))
    root = args.root.resolve()
    model_md5 = hashlib.md5(args.model.read_bytes()).hexdigest()
    if model_md5 != MODEL_MD5:
        raise RuntimeError(f"Model checksum differs from official isnet-anime: {model_md5}")
    if args.benchmark_frame:
        benchmark(args.model, args.benchmark_frame, args.benchmark_devices, root / "人物预览" / "模型核验")
        return 0
    manifest = json.loads((args.manifest or root / "索引" / "manifest.json").read_text(encoding="utf-8"))
    selected = parse_ids(args.ids)
    sess = None if args.cached_only else session(args.model, args.device)
    failures = []
    for clip in manifest["clips"]:
        if selected and clip["id"] not in selected:
            continue
        if clip.get("status") != "complete":
            print(f"PENDING {clip['id']} source decoding incomplete", flush=True)
            continue
        if args.cached_only:
            cache = root / ".cache" / "alpha" / clip["id"]
            meta_path = root / "人物透明序列" / clip["id"] / "metadata.json"
            existing = json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.is_file() else {}
            if existing.get("source_sha256") != clip["sha256"] or not all((cache / f"frame_{i:06d}.png").is_file() for i in range(1, clip["frame_count"] + 1)):
                print(f"PENDING EXPORT {clip['id']} alpha cache incomplete", flush=True)
                continue
        try:
            reference_path = args.references or root / "人物预览" / "直立基准帧.json"
            references = json.loads(reference_path.read_text(encoding="utf-8")) if reference_path.is_file() else {}
            reference = references.get(clip["id"])
            process_clip(root, clip, sess, model_md5, args.device, args.canvas, args.height, args.force, reference, args.mask_only)
        except Exception as exc:
            failures.append(clip["id"])
            print(f"ERROR {clip['id']}: {type(exc).__name__}: {exc}", file=sys.stderr, flush=True)
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
