#!/usr/bin/env python3
"""Check every transparent PNG and every decoded delivery video frame."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import av
import numpy as np
from PIL import Image

from matte_characters import parse_ids, save_json


def video_check(path, clip, alpha_expected=False, canvas_size=(1792, 1216)):
    with av.open(path) as container:
        stream = container.streams.video[0]
        metadata = {key.lower(): value for key, value in stream.metadata.items()}
        times, dimensions = [], set()
        for frame in container.decode(video=0):
            dimensions.add((frame.width, frame.height))
            times.append(float(frame.pts * frame.time_base))
        duration = container.duration / 1000000 if container.duration else None
    if len(times) != clip["frame_count"]:
        raise ValueError(f"{path.name}: decoded count {len(times)} != {clip['frame_count']}")
    wanted_size = tuple(canvas_size)
    if dimensions != {wanted_size}:
        raise ValueError(f"{path.name}: dimensions {dimensions}")
    error = max(abs(actual - item["time_sec"]) for actual, item in zip(times, clip["frames"]))
    if error > .0011:
        raise ValueError(f"{path.name}: maximum PTS deviation {error}s")
    if alpha_expected and metadata.get("alpha_mode") != "1":
        raise ValueError(f"{path.name}: no WebM alpha_mode=1 metadata")
    return {"decoded_frame_count": len(times), "max_source_pts_error_sec": error,
            "duration_sec": duration, "frame_dimensions": list(wanted_size), "stream_metadata": metadata}


def check_clip(root, clip):
    ident = clip["id"]
    folder = root / "人物透明序列" / ident
    meta = json.loads((folder / "metadata.json").read_text(encoding="utf-8"))
    if meta.get("status") != "complete":
        raise ValueError(f"{ident}: processing status {meta.get('status')}")
    if meta.get("version") != 4 or meta.get("background_refinement_version") != 1:
        raise ValueError(f"{ident}: obsolete character export version")
    if (ident == "LZ035" and meta.get("attached_watermark_cleanup_version") != 2) or (ident == "LZ027" and meta.get("purple_cap_attachment_fix_version") != 1):
        raise ValueError(f"{ident}: final reviewed local correction missing")
    if (ident == "LZ019" and meta.get("source_watermark_external_fragment_cleanup_version") != 1) or (ident == "LZ021" and meta.get("localized_arm_gap_cleanup_version") != 1):
        raise ValueError(f"{ident}: final local background/watermark correction missing")
    if meta["source_sha256"] != clip["sha256"] or meta["frame_count"] != clip["frame_count"]:
        raise ValueError(f"{ident}: source/frame metadata mismatch")
    expected = [f"frame_{number:06d}.png" for number in range(1, clip["frame_count"] + 1)]
    canvas_size = tuple(meta["transform"]["canvas_size"])
    preview_size = tuple(meta["checkerboard_preview_size"])
    if abs(meta["transform"]["actual_reference_height_pixels"] - 840) > .01 or meta["transform"]["scale_reduced_to_fit"]:
        raise ValueError(f"{ident}: upright body reference height is not fixed at 840px")
    actual = sorted(path.name for path in folder.glob("frame_*.png"))
    if actual != expected:
        raise ValueError(f"{ident}: PNG filenames differ from complete source frame sequence")
    prop_meta = None
    blank_prop_frames = []
    if meta.get("prop_mask_version"):
        prop_folder = root / "道具透明序列" / ident
        prop_meta = json.loads((prop_folder / "metadata.json").read_text(encoding="utf-8"))
        if (meta["prop_mask_version"] != 2 or prop_meta.get("mask_version") != 2 or
                prop_meta.get("status") != "complete" or prop_meta.get("frame_count") != clip["frame_count"] or
                prop_meta.get("source_sha256") != clip["sha256"] or
                prop_meta.get("character_completed_at") != meta["completed_at"] or
                prop_meta.get("transform") != meta["transform"] or
                tuple(prop_meta.get("canvas_size", [])) != canvas_size or
                prop_meta.get("visible_props_only") is not True or
                prop_meta.get("occluded_parts_reconstructed") is not False):
            raise ValueError(f"{ident}: standalone prop metadata differs from final character output")
        if sorted(path.name for path in prop_folder.glob("frame_*.png")) != expected or len(prop_meta["frames"]) != len(expected):
            raise ValueError(f"{ident}: prop sequence is not complete")
    minimum_alpha, maximum_alpha = 255, 0
    bounds = []
    for number, filename in enumerate(expected, start=1):
        with Image.open(folder / filename) as image:
            image.load()
            if image.mode != "RGBA" or image.size != canvas_size:
                raise ValueError(f"{ident}/{filename}: mode or dimensions differ")
            alpha = np.asarray(image.getchannel("A"))
            low, high = int(alpha.min()), int(alpha.max())
            minimum_alpha, maximum_alpha = min(minimum_alpha, low), max(maximum_alpha, high)
            if low != 0 or high != 255:
                raise ValueError(f"{ident}/{filename}: expected transparent background and opaque core; extrema {low},{high}")
            if alpha[0].any() or alpha[-1].any() or alpha[:, 0].any() or alpha[:, -1].any():
                raise ValueError(f"{ident}/{filename}: normalized silhouette touches canvas edge")
            bounds.append(image.getchannel("A").getbbox())
        if meta["frames"][number - 1]["frame"] != number:
            raise ValueError(f"{ident}: per-frame metadata sequence differs")
        if abs(meta["frames"][number - 1]["time_sec"] - clip["frames"][number - 1]["time_sec"]) > 1e-9:
            raise ValueError(f"{ident}: PNG source PTS differs")
        if meta.get("prop_mask_version"):
            prop = root / meta["frames"][number - 1]["prop_transparent_path"]
            with Image.open(prop) as image:
                image.load()
                if image.mode != "RGBA" or image.size != canvas_size:
                    raise ValueError(f"{ident}/{filename}: prop layer mode/dimensions differ")
                prop_alpha = np.asarray(image.getchannel("A"))
                record = prop_meta["frames"][number - 1]
                blank = not bool(prop_alpha.any())
                if (record["frame"] != number or record["time_sec"] != meta["frames"][number - 1]["time_sec"] or
                        record["path"] != prop.relative_to(root).as_posix() or
                        record["fully_transparent"] != blank or
                        record["alpha_bbox"] != (list(image.getchannel("A").getbbox()) if not blank else None) or
                        abs(record["alpha_area_sum"] - float(prop_alpha.sum()) / 255) > .011):
                    raise ValueError(f"{ident}/{filename}: prop frame metadata differs from actual pixels/timing")
                if blank:
                    blank_prop_frames.append(number)
    webm = video_check(root / meta["transparent_video"], clip, True, canvas_size)
    preview = video_check(root / meta["checkerboard_preview"], clip, False, preview_size)
    if not meta.get("webm_validation", {}).get("alpha_verified"):
        raise ValueError(f"{ident}: explicit libvpx alpha-plane decode validation missing")
    return {"clip_id": ident, "status": "passed", "png_frame_count": len(expected),
            "png_alpha_extrema": [minimum_alpha, maximum_alpha], "all_pngs_decoded": True,
            "webm": webm, "checkerboard_preview": preview,
            "source_crop_frames": meta["source_crop_frames"], "anomaly_frames": meta["anomaly_frames"],
            "source_watermark_occlusion_frames": meta.get("source_watermark_occlusion_frames", []),
            "scale_reduced_to_fit": meta["transform"]["scale_reduced_to_fit"],
            "prop_supplemented_frame_count": len(meta.get("prop_alpha_supplement_frames", [])),
            "standalone_prop_sequence_verified": prop_meta is not None,
            "fully_transparent_prop_frames": blank_prop_frames,
            "manual_visual_review": "not implied by this automated validation"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path("丽兹素材库"))
    parser.add_argument("--ids", nargs="+")
    args = parser.parse_args()
    root = args.root.resolve()
    manifest = json.loads((root / "索引" / "manifest.json").read_text(encoding="utf-8"))
    selected = parse_ids(args.ids)
    results = []
    for clip in manifest["clips"]:
        if selected and clip["id"] not in selected:
            continue
        try:
            result = check_clip(root, clip)
        except Exception as exc:
            result = {"clip_id": clip["id"], "status": "failed", "error": f"{type(exc).__name__}: {exc}"}
        print(json.dumps(result, ensure_ascii=False), flush=True)
        results.append(result)
    report = {"clips": results, "passed_clip_count": sum(r["status"] == "passed" for r in results),
              "failed_clip_count": sum(r["status"] == "failed" for r in results),
              "validated_rgba_frame_count": sum(r.get("png_frame_count", 0) for r in results)}
    output = root / "人物预览" / ("全量交付校验.json" if not selected else "局部交付校验.json")
    save_json(output, report)
    return 1 if report["failed_clip_count"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
