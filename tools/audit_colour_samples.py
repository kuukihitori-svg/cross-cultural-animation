#!/usr/bin/env python3
"""Run one delivery audit of the three RGB-only colour samples; no monitoring.

Only this report is written: <sample>/审阅/交付核验.json. Source assets, sample
frames, masks, metadata, review pages and videos are never modified. Lightness
and protected-colour diagnostics are exporter records, explicitly identified as
such; PNG alpha, unchanged exterior RGB, applied labels, hashes and video PTS
are checked independently here.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
import sys
from datetime import datetime, timezone
from fractions import Fraction
from pathlib import Path

import av
import numpy as np
from PIL import Image

EXPECTED_IDS = ("LZ001", "LZ009", "LZ014")
FRAMES_PER_CLIP = 121
EXPECTED_FRAME_COUNT = 363
CANVAS = (1792, 1216)
PENDING = "sample_pending_user_confirmation"
PTS_TOLERANCE = 0.0011
LIGHTNESS_LIMIT = 2.0
NEGATIVE_REVIEW_STATUS = ("failed", "failure", "needs_correction", "需修正", "不通过")


def read_json(path: Path) -> dict:
    value = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(value, dict):
        raise ValueError(f"Expected JSON object: {path}")
    return value


def rooted_path(root: Path, relative: str) -> Path:
    """Resolve a declared relative path in the declared root, without escape."""
    if not isinstance(relative, str) or not relative or Path(relative).is_absolute():
        raise ValueError(f"Expected nonempty relative path: {relative!r}")
    path = (root / relative).resolve()
    if not path.is_relative_to(root.resolve()):
        raise ValueError(f"Path leaves its declared root: {relative}")
    return path


def numeric(value, context: str) -> float:
    if isinstance(value, bool):
        raise ValueError(f"Expected finite number: {context}")
    result = float(value)
    if not math.isfinite(result):
        raise ValueError(f"Expected finite number: {context}")
    return result


def ordered_rows(value, key: str, expected: list, context: str) -> list[dict]:
    if not isinstance(value, list) or any(not isinstance(row, dict) for row in value):
        raise ValueError(f"Expected record list: {context}")
    if [row.get(key) for row in value] != expected:
        raise ValueError(f"Missing, duplicate or unordered records: {context}")
    return value


class Audit:
    def __init__(self):
        self.errors: list[str] = []
        self.files: dict[Path, dict] = {}

    def check(self, condition, message: str) -> bool:
        passed = bool(condition)
        if not passed:
            self.errors.append(message)
        return passed

    def digest(self, path: Path) -> str:
        path = path.resolve()
        if not path.is_file():
            raise ValueError(f"Missing file: {path}")
        before = path.stat()
        hasher = hashlib.sha256()
        with path.open("rb") as handle:
            for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                hasher.update(chunk)
        after = path.stat()
        self.check((before.st_size, before.st_mtime_ns) == (after.st_size, after.st_mtime_ns),
                   f"File changed during hash read: {path}")
        actual = hasher.hexdigest()
        if path in self.files:
            self.check(self.files[path]["sha256"] == actual, f"File changed during audit: {path}")
        self.files[path] = {"sha256": actual, "size": after.st_size, "mtime_ns": after.st_mtime_ns}
        return actual

    def hash_matches(self, path: Path, expected, context: str) -> str:
        actual = self.digest(path)
        valid = isinstance(expected, str) and bool(re.fullmatch(r"[0-9a-f]{64}", expected))
        self.check(valid and actual == expected, f"SHA256 mismatch: {context}")
        return actual

    def check_stable(self):
        for path, stamp in self.files.items():
            if not path.is_file():
                self.check(False, f"File removed during audit: {path}")
            else:
                stat = path.stat()
                self.check((stat.st_size, stat.st_mtime_ns) == (stamp["size"], stamp["mtime_ns"]),
                           f"File changed during audit: {path}")


def load_rgba(path: Path) -> np.ndarray:
    with Image.open(path) as image:
        if image.format != "PNG" or image.mode != "RGBA" or image.size != CANVAS:
            raise ValueError(f"Expected {CANVAS[0]}x{CANVAS[1]} RGBA PNG: {path}")
        return np.array(image, dtype=np.uint8)


def load_labels(path: Path) -> np.ndarray:
    with Image.open(path) as image:
        if image.format != "PNG" or image.mode != "P" or image.size != CANVAS:
            raise ValueError(f"Expected {CANVAS[0]}x{CANVAS[1]} palette-mode PNG mask: {path}")
        return np.array(image, dtype=np.uint8)


def video_check(audit: Audit, path: Path, recorded: dict, expected_pts: list[float], alpha: bool) -> dict:
    checksum = audit.digest(path)
    pts = []
    with av.open(str(path)) as container:
        for frame in container.decode(video=0):
            if frame.pts is None or frame.time_base is None:
                raise ValueError(f"Video has a frame without PTS: {path}")
            pts.append(float(frame.pts * frame.time_base))
    audit.check(len(pts) == len(expected_pts), f"Video frame count mismatch: {path.name}")
    audit.check(all(b > a for a, b in zip(pts, pts[1:])), f"Non-increasing video PTS: {path.name}")
    error = max((abs(a - b) for a, b in zip(pts, expected_pts)), default=None)
    audit.check(error is not None and error <= PTS_TOLERANCE, f"Video PTS error exceeds {PTS_TOLERANCE}s: {path.name}")
    if not isinstance(recorded, dict):
        raise ValueError(f"Missing recorded video validation: {path.name}")
    audit.check(recorded.get("decoded_frame_count") == len(expected_pts), f"Recorded video frame count mismatch: {path.name}")
    recorded_error = numeric(recorded.get("max_source_pts_error_sec"), f"{path.name} recorded PTS error")
    audit.check(0 <= recorded_error <= PTS_TOLERANCE, f"Recorded video PTS error invalid: {path.name}")
    audit.check(error is not None and abs(recorded_error - error) <= 1e-9, f"Recorded and decoded video PTS error disagree: {path.name}")
    if alpha:
        audit.check(recorded.get("alpha_verified") is True, f"Recorded transparent-video alpha validation failed: {path.name}")
    return {"sha256": checksum, "decoded_frame_count": len(pts), "max_source_pts_error_sec": error,
            "pts_validation": "independently_decoded", "metadata_validation": recorded,
            "alpha_validation_source": "exporter_record" if alpha else "not_applicable"}


def audit_clip(audit: Audit, library: Path, sample: Path, project: Path, clip: dict,
               reviewed: dict, source: dict, reference_sha: str) -> dict:
    cid = clip["id"]
    expected_numbers = list(range(1, FRAMES_PER_CLIP + 1))
    for name, record in (("sample index", clip), ("review manifest", reviewed), ("source manifest", source)):
        audit.check(record.get("frame_count") == FRAMES_PER_CLIP, f"{cid}: {name} must declare 121 frames")
    new_dir = rooted_path(sample, clip["rgba_directory"])
    original_dir = library / "人物透明序列" / cid
    mask_dir = sample / "应用蒙版" / cid
    meta_path = new_dir / "metadata.json"
    base_meta_path = original_dir / "metadata.json"
    metadata_sha = audit.hash_matches(meta_path, reviewed.get("metadata_sha256"), f"{cid} review metadata")
    base_sha = audit.hash_matches(base_meta_path, reviewed.get("original_metadata_sha256"), f"{cid} review original metadata")
    meta, base = read_json(meta_path), read_json(base_meta_path)
    audit.check(meta.get("clip_id") == cid and base.get("clip_id") == cid, f"{cid}: metadata ID mismatch")
    audit.check(meta.get("status") == PENDING, f"{cid}: sample must remain pending user confirmation")
    audit.check(base.get("status") == "complete", f"{cid}: main-library export incomplete")
    audit.check(meta.get("frame_count") == FRAMES_PER_CLIP and base.get("frame_count") == FRAMES_PER_CLIP, f"{cid}: metadata frame count mismatch")
    audit.check(meta.get("base_metadata_sha256") == base_sha, f"{cid}: metadata main-library SHA256 mismatch")
    audit.check(base.get("source_sha256") == source.get("sha256"), f"{cid}: main-library metadata source-video hash mismatch")
    audit.check(meta.get("base_export_completed_at") == base.get("completed_at"), f"{cid}: main-library export timestamp mismatch")
    audit.check(meta.get("transform") == base.get("transform"), f"{cid}: fixed transform differs from main library")
    audit.check(meta.get("transform", {}).get("canvas_size") == list(CANVAS), f"{cid}: metadata canvas mismatch")
    audit.check(meta.get("reference_sha256") == reference_sha, f"{cid}: reference SHA256 mismatch")
    palette_sha = audit.hash_matches(sample / "参考" / "色彩锚点.json", meta.get("palette_sha256"), f"{cid} reference palette")
    code = rooted_path(project, meta["mask_code_source_project_relative"])
    config = rooted_path(sample, meta["mask_config_source"])
    code_sha = audit.hash_matches(code, meta.get("mask_code_sha256"), f"{cid} declared mask code")
    config_sha = audit.hash_matches(config, meta.get("mask_config_sha256"), f"{cid} declared mask configuration")
    labels = meta.get("applied_mask_labels", {})
    audit.check(set(labels) == {str(i) for i in range(10)}, f"{cid}: metadata labels must be exactly 0–9")
    audit.check(meta.get("alpha_pixel_identical_all_frames") is True, f"{cid}: all-frame alpha validation flag missing")
    status = str(meta.get("review_status", ""))
    audit.check(not any(word in status.lower() for word in NEGATIVE_REVIEW_STATUS), f"{cid}: review status reports correction or failure")
    index_status = str(clip.get("review_status", ""))
    audit.check(not any(word in index_status.lower() for word in NEGATIVE_REVIEW_STATUS), f"{cid}: index review status reports correction or failure")
    rows = ordered_rows(meta.get("frames"), "frame", expected_numbers, f"{cid} metadata frames")
    index_rows = ordered_rows(clip.get("frames"), "frame", expected_numbers, f"{cid} index frames")
    review_rows = ordered_rows(reviewed.get("frames"), "frame", expected_numbers, f"{cid} review frames")
    source_rows = ordered_rows(source.get("frames"), "frame", expected_numbers, f"{cid} source frames")
    base_rows = ordered_rows(base.get("frames"), "frame", expected_numbers, f"{cid} main-library metadata frames")
    expected_names = {f"frame_{number:06d}.png" for number in expected_numbers}
    for kind, directory in (("sample PNG", new_dir), ("source PNG", original_dir), ("applied mask", mask_dir)):
        audit.check({p.name for p in directory.glob("*.png")} == expected_names, f"{cid}: missing or extra {kind} files")
    audit.check(abs(numeric(clip.get("duration_sec"), f"{cid} index duration") - numeric(source.get("duration_sec"), f"{cid} source duration")) <= 1e-9,
                f"{cid}: index duration differs from source manifest")

    pages = reviewed.get("pages")
    if not isinstance(pages, list) or not pages:
        raise ValueError(f"{cid}: missing contact-sheet pages")
    ordered_rows(pages, "page", list(range(1, len(pages) + 1)), f"{cid} review pages")
    coverage, page_of_frame, page_hashes = [], {}, []
    for page in pages:
        start, end = int(page["start_frame"]), int(page["end_frame"])
        page_numbers = list(range(start, end + 1))
        audit.check(end >= start and page.get("frame_count") == len(page_numbers), f"{cid}: page {page['page']} frame count mismatch")
        coverage.extend(page_numbers)
        page_of_frame.update({number: page["page"] for number in page_numbers})
        checksum = audit.hash_matches(rooted_path(sample, page["path"]), page.get("sha256"), f"{cid} page {page['page']}")
        page_hashes.append({"path": page["path"], "sha256": checksum, "frame_count": len(page_numbers)})
    audit.check(coverage == expected_numbers, f"{cid}: contact sheets do not cover frames 1–121 exactly once")

    max_alpha_delta = changed_exterior = mask_mismatch = changed_count = checked = 0
    max_L, max_L_frame = -1.0, None
    label_counts = np.zeros(10, dtype=np.int64)
    frame_details, pts = [], []
    for row, index_row, review_row, source_row, base_row in zip(rows, index_rows, review_rows, source_rows, base_rows):
        n = row["frame"]
        context = f"{cid} #{n:06d}"
        time_sec = numeric(source_row.get("time_sec"), f"{context} source time")
        pts.append(time_sec)
        for name, frame_row in (("index", index_row), ("metadata", row), ("main-library metadata", base_row)):
            audit.check(abs(numeric(frame_row.get("time_sec"), f"{context} {name} time") - time_sec) <= 1e-12, f"{context}: {name} source PTS mismatch")
        if source_row.get("pts") is not None and source_row.get("time_base") is not None:
            raw_sec = float(int(source_row["pts"]) * Fraction(source_row["time_base"]))
            audit.check(abs(raw_sec - numeric(source_row.get("pts_seconds"), f"{context} source PTS seconds")) <= 1e-9,
                        f"{context}: inconsistent source PTS/time base")
        audit.check(review_row.get("page") == page_of_frame.get(n), f"{context}: incorrect contact-sheet page binding")
        name = f"frame_{n:06d}.png"
        old_path, new_path, mask_path = original_dir / name, new_dir / name, mask_dir / name
        old_sha = audit.hash_matches(old_path, row.get("source_rgba_sha256"), f"{context} source RGBA")
        new_sha = audit.hash_matches(new_path, row.get("sample_rgba_sha256"), f"{context} corrected RGBA")
        audit.check(review_row.get("original_sha256") == old_sha, f"{context}: review source RGBA hash mismatch")
        audit.check(review_row.get("corrected_sha256") == new_sha, f"{context}: review corrected RGBA hash mismatch")
        mask_sha = audit.digest(mask_path)
        if "applied_mask_sha256" in row:
            audit.check(row["applied_mask_sha256"] == mask_sha, f"{context}: applied mask hash mismatch")
        old, new, mask = load_rgba(old_path), load_rgba(new_path), load_labels(mask_path)
        delta = int(np.abs(old[..., 3].astype(np.int16) - new[..., 3].astype(np.int16)).max())
        max_alpha_delta = max(max_alpha_delta, delta)
        audit.check(delta == 0 and row.get("alpha_pixel_identical") is True, f"{context}: alpha differs from main library")
        alpha_sha = hashlib.sha256(old[..., 3].tobytes()).hexdigest()
        audit.check(row.get("alpha_sha256") == alpha_sha, f"{context}: raw alpha-pixel hash mismatch")
        changed = np.any(old[..., :3] != new[..., :3], axis=2)
        exterior = int(np.count_nonzero(changed & (old[..., 3] == 0)))
        changed_exterior += exterior
        audit.check(exterior == 0 and row.get("transparent_rgb_unchanged") is True, f"{context}: RGB at alpha=0 was changed")
        valid_labels = int(mask.max()) <= 9
        audit.check(valid_labels, f"{context}: mask contains labels outside 0–9")
        mismatched = int(np.count_nonzero((mask != 0) != changed))
        mask_mismatch += mismatched
        audit.check(mismatched == 0, f"{context}: nonzero labels do not exactly match changed RGB pixels")
        if valid_labels:
            label_counts += np.bincount(mask.ravel(), minlength=10)
        count = int(changed.sum())
        changed_count += count
        audit.check(row.get("changed_rgb_pixels") == count, f"{context}: recorded changed RGB pixel count mismatch")
        Lmax = numeric(row.get("lightness_abs_max"), f"{context} recorded maximum L error")
        Lmean = numeric(row.get("lightness_abs_mean"), f"{context} recorded mean L error")
        audit.check(0 <= Lmean <= Lmax <= LIGHTNESS_LIMIT, f"{context}: recorded L error outside exporter limit")
        audit.check(row.get("protected_face_skin_bow_gold_unchanged") is True, f"{context}: protected-colour exporter validation failed")
        if Lmax > max_L:
            max_L, max_L_frame = Lmax, n
        frame_details.append({"frame": n, "time_sec": time_sec, "source_rgba_sha256": old_sha,
                              "sample_rgba_sha256": new_sha, "applied_mask_sha256": mask_sha,
                              "alpha_sha256": alpha_sha, "changed_rgb_pixels": count})
        checked += 1
        if n % 30 == 0 or n == FRAMES_PER_CLIP:
            print(f"{cid}: {n}/{FRAMES_PER_CLIP} PNG pairs and applied masks checked", flush=True)
    audit.check(all(b > a for a, b in zip(pts, pts[1:])), f"{cid}: source PTS is not strictly increasing")
    videos = {
        "alpha_video": video_check(audit, rooted_path(sample, clip["alpha_video"]), meta.get("alpha_video_validation"), pts, True),
        "comparison_video": video_check(audit, rooted_path(sample, clip["comparison_video"]), meta.get("comparison_video_validation"), pts, False),
    }
    gold_notes = [note for note in meta.get("notes", []) if isinstance(note, str) and "金" in note and "保留" in note]
    if cid == "LZ014":
        audit.check(bool(gold_notes), "LZ014: metadata must disclose preserved original gold pattern and skirt difference")
        audit.check(any(isinstance(note, str) and "金" in note and "保留" in note for note in clip.get("notes", [])),
                    "LZ014: sample index must retain the gold-pattern limitation")
    return {"id": cid, "frame_count": checked, "status": meta["status"], "review_status": status,
            "metadata_sha256": metadata_sha, "base_metadata_sha256": base_sha,
            "reference_sha256": reference_sha, "palette_sha256": palette_sha,
            "mask_code_source_project_relative": meta["mask_code_source_project_relative"], "mask_code_sha256": code_sha,
            "mask_config_source": meta["mask_config_source"], "mask_config_sha256": config_sha,
            "canvas_size": list(CANVAS), "png_mode": "RGBA", "alpha_max_abs_difference": max_alpha_delta,
            "alpha_pixel_identical_all_frames": max_alpha_delta == 0, "changed_rgb_pixels_total": changed_count,
            "changed_rgb_pixels_at_alpha_zero": changed_exterior, "applied_mask_mode": "P",
            "applied_mask_label_values": list(range(10)), "applied_mask_label_pixel_counts": label_counts.tolist(),
            "applied_mask_vs_rgb_change_mismatch_pixels": mask_mismatch,
            "lightness_abs_max": max_L, "lightness_abs_max_frame": max_L_frame,
            "lightness_validation_source": "per_frame_exporter_metadata_not_recomputed",
            "protected_colour_validation_source": "per_frame_exporter_metadata",
            "video_validation": videos, "review_page_count": len(pages), "review_pages": page_hashes,
            "limitations": gold_notes, "frames": frame_details}


def error_count(value, context: str) -> int:
    if isinstance(value, list):
        return len(value)
    if isinstance(value, int) and not isinstance(value, bool) and value >= 0:
        return value
    raise ValueError(f"Expected nonnegative error count or error list: {context}")


def browser_check(audit: Audit, sample: Path, index_sha: str) -> dict:
    path = sample / "审阅" / "浏览功能核验.json"
    checksum = audit.digest(path)
    data = read_json(path)
    audit.check(data.get("status") == "pass", "Browser functional verification must have status=pass")
    fields = ("js_error_count", "javascript_error_count", "js_errors", "javascript_errors")
    counts = {key: error_count(data[key], key) for key in fields if key in data}
    audit.check(bool(counts), "Browser verification must explicitly record JavaScript error count/list")
    audit.check(all(value == 0 for value in counts.values()), "Browser verification reports JavaScript errors")
    console_fields = ("console_errors", "console_error_count")
    console = {key: error_count(data[key], key) for key in console_fields if key in data}
    audit.check(all(value == 0 for value in console.values()), "Browser verification reports console errors")
    if "sample_index_sha256" in data:
        audit.check(data["sample_index_sha256"] == index_sha, "Browser verification sample-index hash is stale")
    for field in ("index_html_sha256", "html_sha256"):
        if field in data:
            audit.hash_matches(sample / "index.html", data[field], f"browser {field}")
    return {"path": path.relative_to(sample).as_posix(), "sha256": checksum, "status": data.get("status"),
            "javascript_error_counts": counts, "console_error_counts": console, "record": data}


def manual_records(audit: Audit, sample: Path, paths: list[str], index_sha: str, clips: list[dict]) -> list[dict]:
    """Auto-discovered human-review records are informational unless failing.

    Explicit --manual-review records additionally require current index/metadata,
    complete frame coverage and current page hashes. No filename is mandatory.
    """
    explicit = bool(paths)
    found = [rooted_path(sample, value) for value in paths] if explicit else sorted((sample / "审阅").glob("人工复核*.json"))
    by_id = {clip["id"]: clip for clip in clips}
    summaries = []
    for path in found:
        checksum, data = audit.digest(path), read_json(path)
        status = str(data.get("status", ""))
        audit.check(not any(word in status.lower() for word in NEGATIVE_REVIEW_STATUS), f"Manual review reports correction or failure: {path.name}")
        cid = data.get("clip_id")
        if explicit:
            audit.check("passed" in status.lower() or status.lower() == "pass", f"Manual review is not passed: {path.name}")
            audit.check(data.get("sample_index_sha256") == index_sha, f"Manual review index hash is stale: {path.name}")
            if cid not in by_id:
                raise ValueError(f"Manual review has unknown clip ID: {path.name}")
            clip = by_id[cid]
            audit.check(data.get("metadata_sha256") == clip.get("metadata_sha256"), f"Manual review metadata hash is stale: {path.name}")
            audit.check(data.get("reviewed_frame_count") == FRAMES_PER_CLIP, f"Manual review frame coverage incomplete: {path.name}")
            audit.check(data.get("reviewed_frame_range") == [1, FRAMES_PER_CLIP], f"Manual review range incomplete: {path.name}")
            pages = data.get("reviewed_pages", [])
            current = {page["path"]: page["sha256"] for page in clip.get("review_pages", [])}
            audit.check({page.get("path") for page in pages} == set(current), f"Manual review page coverage incomplete: {path.name}")
            for page in pages:
                audit.check(page.get("sha256") == current.get(page.get("path")), f"Manual review page hash is stale: {path.name}")
        summaries.append({"path": path.relative_to(sample).as_posix(), "sha256": checksum,
                          "clip_id": cid, "status": status, "reviewed_frame_count": data.get("reviewed_frame_count"),
                          "user_confirmation": data.get("user_confirmation", "pending"),
                          "binding_validation": "checked" if explicit else "collected_only"})
    return summaries


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--library", type=Path, default=Path("丽兹素材库"))
    parser.add_argument("--sample-dir", default="校色样片/v1", help="Sample directory relative to --library")
    parser.add_argument("--manual-review", action="append", default=[], metavar="RELATIVE_JSON",
                        help="Optionally require and verify this manual-review JSON relative to the sample directory; repeat for multiple files")
    args = parser.parse_args()
    library = args.library.resolve()
    sample = rooted_path(library, args.sample_dir)
    project = Path(__file__).resolve().parent.parent
    output = sample / "审阅" / "交付核验.json"
    audit = Audit()
    report = {"version": 1, "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
              "status": "failed", "sample_status": PENDING, "user_confirmation": "pending",
              "expected_ids": list(EXPECTED_IDS), "expected_frame_count": EXPECTED_FRAME_COUNT,
              "canvas_size": list(CANVAS), "clips": [], "manual_reviews": [],
              "scope": "one_shot_delivery_audit",
              "limitations": ["LZ014 保留原片金色纹样与裙型，不能视为与四视图完全同款；样片仍等待用户确认。",
                              "L误差和受保护颜色验证来自逐帧导出metadata；本脚本独立核验PNG、alpha、外部RGB、应用标签、哈希及视频PTS。"]}
    try:
        index_path, review_path = sample / "样片索引.json", sample / "审阅" / "manifest.json"
        source_path = library / "索引" / "manifest.json"
        index_sha, review_sha, source_sha = audit.digest(index_path), audit.digest(review_path), audit.digest(source_path)
        index, review, source = read_json(index_path), read_json(review_path), read_json(source_path)
        report["sample_status"] = index.get("status")
        audit.check(index.get("status") == PENDING, "Sample index must remain pending user confirmation")
        audit.check(not any(word in str(review.get("status", "")).lower() for word in NEGATIVE_REVIEW_STATUS),
                    "Review manifest reports correction or failure")
        audit.check(review.get("sample_index_sha256") == index_sha, "Review manifest sample-index hash is stale")
        audit.check(review.get("frame_pair_count") == EXPECTED_FRAME_COUNT, "Review manifest must declare 363 frame pairs")
        clips = ordered_rows(index.get("clips"), "id", list(EXPECTED_IDS), "sample index clips")
        review_clips = ordered_rows(review.get("clips"), "id", list(EXPECTED_IDS), "review manifest clips")
        source_clips = source.get("clips", [])
        if not isinstance(source_clips, list):
            raise ValueError("Missing source-manifest clips")
        by_id = {cid: [c for c in source_clips if c.get("id") == cid] for cid in EXPECTED_IDS}
        if any(len(matches) != 1 for matches in by_id.values()):
            raise ValueError("Missing or duplicate selected clips in source manifest")
        reference = rooted_path(sample, index["reference"])
        reference_sha = audit.hash_matches(reference, review.get("reference_sha256"), "review reference")
        report["inputs"] = {"sample_index_sha256": index_sha, "review_manifest_sha256": review_sha,
                            "source_manifest_sha256": source_sha, "reference_sha256": reference_sha}
        for clip, reviewed in zip(clips, review_clips):
            errors_before = len(audit.errors)
            try:
                result = audit_clip(audit, library, sample, project, clip, reviewed, by_id[clip["id"]][0], reference_sha)
                result["audit_status"] = "pass" if len(audit.errors) == errors_before else "failed"
                report["clips"].append(result)
            except Exception as exc:
                audit.errors.append(f"{clip['id']}: {type(exc).__name__}: {exc}")
                report["clips"].append({"id": clip["id"], "audit_status": "failed", "frame_count": 0, "error": str(exc)})
        audit.check(review.get("page_count") == sum(len(c.get("pages", [])) for c in review_clips), "Review manifest total page count mismatch")
        report["browser_validation"] = browser_check(audit, sample, index_sha)
        report["manual_reviews"] = manual_records(audit, sample, args.manual_review, index_sha, report["clips"])
    except Exception as exc:
        audit.errors.append(f"{type(exc).__name__}: {exc}")
    try:
        audit.check_stable()
    except OSError as exc:
        audit.errors.append(f"File stability check: {type(exc).__name__}: {exc}")
    total = sum(c.get("frame_count", 0) for c in report["clips"])
    audit.check(total == EXPECTED_FRAME_COUNT, f"Expected 363 audited PNG frames, got {total}")
    report["summary"] = {
        "checked_frame_count": total, "clip_count": len(report["clips"]),
        "alpha_pixel_identical_all_frames": total == EXPECTED_FRAME_COUNT and all(c.get("alpha_pixel_identical_all_frames") is True for c in report["clips"]),
        "changed_rgb_pixels_at_alpha_zero": sum(c.get("changed_rgb_pixels_at_alpha_zero", 0) for c in report["clips"]),
        "applied_mask_vs_rgb_change_mismatch_pixels": sum(c.get("applied_mask_vs_rgb_change_mismatch_pixels", 0) for c in report["clips"]),
        "lightness_abs_max_from_metadata": max((c["lightness_abs_max"] for c in report["clips"] if "lightness_abs_max" in c), default=None),
        "review_page_count": sum(c.get("review_page_count", 0) for c in report["clips"]),
        "checked_file_count": len(audit.files), "error_count": len(audit.errors),
    }
    report["errors"] = audit.errors
    report["status"] = "pass" if not audit.errors else "failed"
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    print(f"Delivery audit {report['status']}: {total}/{EXPECTED_FRAME_COUNT} PNG frames, {len(audit.errors)} errors", flush=True)
    print(output, flush=True)
    for error in audit.errors[:20]:
        print(f"ERROR: {error}", file=sys.stderr)
    return 0 if report["status"] == "pass" else 1


if __name__ == "__main__":
    sys.exit(main())
