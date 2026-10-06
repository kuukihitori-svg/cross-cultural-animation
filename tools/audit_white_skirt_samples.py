#!/usr/bin/env python3
"""One-shot v2/v3/v4 white-skirt delivery audit; writes only 审阅/交付核验.json.

Independently checks all 363 PNGs against preserved main and v1 frames. Skirt
RGB may brighten or lose gold; no old lightness limit or gold-protection claim
is reused. White is not defined as RGB 255: reference lavender shadows remain
a visual-review question. No scheduling, monitoring, or asset mutation.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from datetime import datetime, timezone
from fractions import Fraction
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

from audit_colour_samples import (
    Audit, CANVAS, EXPECTED_IDS, EXPECTED_FRAME_COUNT, FRAMES_PER_CLIP,
    NEGATIVE_REVIEW_STATUS, PENDING, browser_check, load_labels, load_rgba,
    numeric, ordered_rows, read_json, rooted_path, video_check,
)
from render_colour_samples import load_boundary_review

NUMBERS = list(range(1, FRAMES_PER_CLIP + 1))
WAIST_PAGE_NUMBERS = list(range(1, 12))
GOLD_RULE = {"colour_space": "OpenCV uint8 RGB-to-HSV", "hue_scale": [0, 179],
             "hue_inclusive": [12, 42], "saturation_gt": .14, "value_gt": .24,
             "region": "saved skirt mask > 0 and source alpha > 0"}


def load_skirt(path: Path) -> np.ndarray:
    with Image.open(path) as im:
        if im.format != "PNG" or im.mode != "L" or im.size != CANVAS:
            raise ValueError(f"Expected {CANVAS} L-mode skirt mask: {path}")
        return np.array(im, dtype=np.uint8)


def gold_count(rgba: np.ndarray, region: np.ndarray) -> int:
    hsv = cv2.cvtColor(rgba[..., :3], cv2.COLOR_RGB2HSV)
    gold = ((hsv[..., 0] >= 12) & (hsv[..., 0] <= 42)
            & (hsv[..., 1].astype(np.float32) / 255 > .14)
            & (hsv[..., 2].astype(np.float32) / 255 > .24))
    return int(np.count_nonzero(gold & region & (rgba[..., 3] > 0)))


def page_check(audit: Audit, sample: Path, cid: str, reviewed: dict) -> tuple[list, dict]:
    pages = reviewed.get("pages", [])
    if not pages:
        raise ValueError(f"{cid}: missing contact sheets")
    ordered_rows(pages, "page", list(range(1, len(pages) + 1)), f"{cid} pages")
    coverage, bindings = [], {}
    for page in pages:
        start, end = int(page["start_frame"]), int(page["end_frame"])
        numbers = list(range(start, end + 1))
        audit.check(bool(numbers) and page.get("frame_count") == len(numbers),
                    f"{cid}: page {page['page']} count mismatch")
        coverage.extend(numbers)
        bindings.update({n: page["page"] for n in numbers})
        audit.hash_matches(rooted_path(sample, page["path"]), page.get("sha256"),
                           f"{cid} page {page['page']}")
    audit.check(coverage == NUMBERS, f"{cid}: pages must cover frames 1–121 exactly once")
    return pages, bindings


def waist_page_check(audit: Audit, sample: Path, cid: str, reviewed: dict) -> tuple[list, dict]:
    pages = ordered_rows(reviewed.get("pages"), "page", WAIST_PAGE_NUMBERS, f"{cid} waist pages")
    coverage, bindings = [], {}
    for page in pages:
        number = page["page"]
        start, end = (number - 1) * 12 + 1, min(number * 12, FRAMES_PER_CLIP)
        audit.check(page.get("start_frame") == start and page.get("end_frame") == end,
                    f"{cid}: waist page {number} must cover frames {start}–{end}")
        numbers = list(range(int(page["start_frame"]), int(page["end_frame"]) + 1))
        coverage.extend(numbers)
        bindings.update({n: number for n in numbers})
        audit.hash_matches(rooted_path(sample, page["path"]), page.get("sha256"),
                           f"{cid} waist page {number}")
    audit.check(coverage == NUMBERS, f"{cid}: waist pages must cover frames 1–121 exactly once")
    return pages, bindings


def audit_clip(audit: Audit, library: Path, sample: Path, project: Path,
               clip: dict, reviewed: dict, source: dict, reference_sha: str, waist: dict,
               revision: int = 2) -> dict:
    cid = clip["id"]
    dirs = {"main": library / "人物透明序列" / cid,
            "previous": library / "校色样片" / "v1" / "人物透明序列" / cid,
            "new": rooted_path(sample, clip["rgba_directory"]),
            "applied": sample / "应用蒙版" / cid,
            "skirt": sample / "裙子蒙版" / cid,
            "jacket": sample / "上衣保护蒙版" / cid}
    if revision >= 3:
        dirs["comparison"] = library / "校色样片" / f"v{revision-1}" / "人物透明序列" / cid
    if revision == 4:
        dirs["nonskirt"] = sample / "非裙保护蒙版" / cid
    metas = {key: read_json(dirs[key] / "metadata.json") for key in ("main", "previous", "new")}
    if revision >= 3:
        metas["comparison"] = read_json(dirs["comparison"] / "metadata.json")
    meta, base, previous = metas["new"], metas["main"], metas["previous"]
    meta_sha = audit.hash_matches(dirs["new"] / "metadata.json", reviewed.get("metadata_sha256"), f"{cid} metadata")
    base_sha = audit.hash_matches(dirs["main"] / "metadata.json", meta.get("base_metadata_sha256"), f"{cid} main metadata")
    comparison_dir = dirs["comparison"] if revision >= 3 else dirs["main"]
    comparison_sha = audit.hash_matches(comparison_dir / "metadata.json", reviewed.get("original_metadata_sha256"), f"{cid} comparison metadata")
    previous_sha = audit.hash_matches(dirs["previous"] / "metadata.json", meta.get("previous_sample_metadata_sha256"), f"{cid} v1 metadata")
    for label, record in (("index", clip), ("review", reviewed), ("source", source), ("waist review", waist), *metas.items()):
        audit.check(record.get("frame_count") == FRAMES_PER_CLIP, f"{cid}: {label} must declare 121 frames")
    for label, record in metas.items():
        audit.check(record.get("clip_id") == cid, f"{cid}: {label} metadata ID mismatch")
    audit.check(meta.get("version") == revision, f"{cid}: sample metadata revision mismatch")
    audit.check(meta.get("status") == PENDING and previous.get("status") == PENDING,
                f"{cid}: v1/v{revision} must remain pending user confirmation")
    if revision >= 3:
        audit.check(metas["comparison"].get("version") == revision-1 and metas["comparison"].get("status") == PENDING,
                    f"{cid}: comparison must be the pending v{revision-1} sample")
        audit.check(metas["comparison"].get("transform") == base.get("transform"), f"{cid}: comparison transform differs")
        audit.check(meta.get("comparison_baseline_metadata_sha256") == comparison_sha,
                    f"{cid}: comparison baseline metadata hash mismatch")
    audit.check(base.get("status") == "complete", f"{cid}: main export incomplete")
    audit.check(meta.get("base_metadata_sha256") == base_sha, f"{cid}: base metadata hash mismatch")
    audit.check(meta.get("base_export_completed_at") == base.get("completed_at"), f"{cid}: base timestamp mismatch")
    audit.check(meta.get("transform") == base.get("transform") == previous.get("transform"), f"{cid}: fixed transform differs")
    audit.check(meta.get("transform", {}).get("canvas_size") == list(CANVAS), f"{cid}: canvas mismatch")
    audit.check(base.get("source_sha256") == source.get("sha256"), f"{cid}: source-video hash binding mismatch")
    source_video_sha = audit.hash_matches(rooted_path(library, source["original_path"]), source.get("sha256"), f"{cid} preserved source video")
    audit.check(meta.get("reference_sha256") == reference_sha, f"{cid}: reference hash mismatch")
    palette_sha = audit.hash_matches(sample / "参考" / "色彩锚点.json", meta.get("palette_sha256"), f"{cid} palette")
    expected_mask_code = {2: "tools/skirt_region_masks.py", 3: "tools/skirt_temporal_v3.py", 4: "tools/skirt_boundary_v4.py"}[revision]
    audit.check(meta.get("mask_code_source_project_relative") == expected_mask_code, f"{cid}: unexpected mask-code source")
    audit.check(meta.get("mask_config_source") == ("局部边界矫正.json" if revision == 4 else "裙子蒙版配置.json"), f"{cid}: unexpected mask configuration")
    code_sha = audit.hash_matches(rooted_path(project, meta["mask_code_source_project_relative"]), meta.get("mask_code_sha256"), f"{cid} mask code")
    config_sha = audit.hash_matches(rooted_path(sample, meta["mask_config_source"]), meta.get("mask_config_sha256"), f"{cid} mask configuration")
    fold_colour_sha = None
    if revision >= 3:
        audit.check(meta.get("fold_colour_code_source_project_relative") == "tools/skirt_fold_colour_v3.py",
                    f"{cid}: missing or unexpected fold-colour code source")
        fold_colour_sha = audit.hash_matches(rooted_path(project, meta["fold_colour_code_source_project_relative"]),
                                            meta.get("fold_colour_code_sha256"), f"{cid} fold-colour code")
    inherited_code_sha = None
    if revision == 4:
        audit.check(meta.get("inherited_mask_code_source_project_relative") == "tools/skirt_temporal_v3.py",
                    f"{cid}: missing or unexpected inherited mask-code source")
        inherited_code_sha = audit.hash_matches(rooted_path(project, meta["inherited_mask_code_source_project_relative"]),
                                               meta.get("inherited_mask_code_sha256"), f"{cid} inherited mask code")
        audit.check(meta.get("nonskirt_protected_rgb_pixel_identical_all_frames") is True,
                    f"{cid}: non-skirt protection all-frame RGB flag missing")
        audit.check(meta.get("nonskirt_protection_mask_mode") == "L"
                    and meta.get("nonskirt_protection_mask_values") == [0, 255],
                    f"{cid}: non-skirt protection must declare binary L0/255")
    audit.check(set(meta.get("applied_mask_labels", {})) == {str(i) for i in range(10)}, f"{cid}: labels must describe 0–9")
    audit.check(meta.get("alpha_pixel_identical_all_frames") is True, f"{cid}: alpha all-frame flag missing")
    audit.check(abs(numeric(clip.get("duration_sec"), cid) - numeric(source.get("duration_sec"), cid)) <= 1e-9,
                f"{cid}: source duration differs")
    for record in (meta, clip, reviewed):
        audit.check(not any(s in str(record.get("review_status", record.get("status", ""))).lower()
                            for s in NEGATIVE_REVIEW_STATUS), f"{cid}: record reports review failure")
    names = {f"frame_{n:06d}.png" for n in NUMBERS}
    for key, directory in dirs.items():
        audit.check({p.name for p in directory.glob("*.png")} == names, f"{cid}: missing/extra {key} PNGs")
    rows = {"new": meta["frames"], "main": base["frames"], "previous": previous["frames"],
            "index": clip["frames"], "review": reviewed["frames"], "source": source["frames"]}
    if revision >= 3:
        rows["comparison"] = metas["comparison"]["frames"]
    for label, values in rows.items():
        ordered_rows(values, "frame", NUMBERS, f"{cid} {label} frames")
    pages, bindings = page_check(audit, sample, cid, reviewed)
    waist_pages, waist_bindings = waist_page_check(audit, sample, cid, waist)
    boundary_review = None
    if revision == 4:
        boundary_review = load_boundary_review(library, sample, cid,
                                               audit.digest(sample / "样片索引.json"), revision, audit.digest)
        if boundary_review is None:
            raise ValueError(f"{cid}: missing 22-page high-resolution boundary review proof")
    waist_rows = ordered_rows(waist.get("frames"), "frame", NUMBERS, f"{cid} waist frames")
    if "review_pages" in clip:
        audit.check(clip["review_pages"] == pages, f"{cid}: index page bindings differ")
    totals = {key: 0 for key in ("skirt_edit_pixels", "changed_rgb_pixels", "changed_rgb_pixels_at_alpha_zero",
               "non_skirt_changed_pixels", "coat_changed_pixels", "applied_mask_vs_rgb_change_mismatch_pixels",
               "gold_stripe_source_pixels", "main_gold_pixels_in_skirt", "remaining_gold_pixels_in_skirt",
               "nonskirt_protected_changed_pixels", "nonskirt_skirt_eligibility_overlap_pixels")}
    details, pts, label_counts = [], [], np.zeros(10, dtype=np.int64)
    alpha_ok = True
    for i, n in enumerate(NUMBERS):
        context, name = f"{cid} #{n:06d}", f"frame_{n:06d}.png"
        row, src = rows["new"][i], rows["source"][i]
        t = numeric(src["time_sec"], context)
        pts.append(t)
        for label in ("new", "main", "previous", "index"):
            audit.check(abs(numeric(rows[label][i]["time_sec"], context) - t) <= 1e-12, f"{context}: {label} PTS mismatch")
        if src.get("pts") is not None and src.get("time_base") is not None:
            audit.check(abs(float(int(src["pts"]) * Fraction(src["time_base"])) - numeric(src["pts_seconds"], context)) <= 1e-9,
                        f"{context}: inconsistent raw source PTS")
        hashes = {"main": audit.hash_matches(dirs["main"] / name, row.get("source_rgba_sha256"), context + " main"),
                  "previous": audit.hash_matches(dirs["previous"] / name, row.get("previous_sample_rgba_sha256"), context + " v1"),
                  "new": audit.hash_matches(dirs["new"] / name, row.get("sample_rgba_sha256"), context + f" v{revision}"),
                  "applied": audit.digest(dirs["applied"] / name), "skirt": audit.digest(dirs["skirt"] / name),
                  "jacket": audit.hash_matches(dirs["jacket"] / name, row.get("jacket_protection_sha256"), context + " jacket protection")}
        hashes["comparison"] = (audit.hash_matches(dirs["comparison"] / name, rows["comparison"][i].get("sample_rgba_sha256"), context + f" comparison v{revision-1}")
                                if revision >= 3 else hashes["main"])
        if revision == 4:
            hashes["nonskirt"] = audit.hash_matches(dirs["nonskirt"] / name, row.get("nonskirt_protection_sha256"),
                                                     context + " non-skirt protection")
            for role, directory, field in (("skirt", "裙子蒙版", "skirt_mask_sha256"),
                                            ("jacket", "上衣保护蒙版", "jacket_protection_sha256")):
                hashes["inherited_" + role] = audit.hash_matches(library / "校色样片" / "v3" / directory / cid / name,
                                                                 rows["comparison"][i].get(field),
                                                                 context + " preserved v3 " + role + " baseline mask")
        prev_row, review_row = rows["previous"][i], rows["review"][i]
        audit.check(prev_row.get("sample_rgba_sha256") == hashes["previous"] and prev_row.get("source_rgba_sha256") == hashes["main"],
                    f"{context}: v1 provenance mismatch")
        audit.check(review_row.get("original_sha256") == hashes["comparison"] and review_row.get("corrected_sha256") == hashes["new"],
                    f"{context}: review frame hashes mismatch")
        audit.check(review_row.get("page") == bindings.get(n), f"{context}: review-page binding mismatch")
        waist_row = waist_rows[i]
        audit.check(waist_row.get("v1_sha256") == hashes["previous"] and waist_row.get("v2_sha256") == hashes["new"],
                    f"{context}: waist v1/v{revision} frame hashes mismatch")
        audit.check(waist_row.get("page") == waist_bindings.get(n), f"{context}: waist review-page binding mismatch")
        for field, key in (("applied_mask_sha256", "applied"), ("skirt_mask_sha256", "skirt")):
            if field in row:
                audit.check(row[field] == hashes[key], f"{context}: {field} mismatch")
        old, prev, new = (load_rgba(dirs[key] / name) for key in ("main", "previous", "new"))
        skirt, applied = load_skirt(dirs["skirt"] / name), load_labels(dirs["applied"] / name)
        jacket = load_skirt(dirs["jacket"] / name)
        nonskirt = load_skirt(dirs["nonskirt"] / name) if revision == 4 else np.zeros_like(jacket)
        audit.check(np.all((jacket == 0) | (jacket == 255)), f"{context}: jacket protection must use only L0/255")
        if revision == 4:
            audit.check(np.all((nonskirt == 0) | (nonskirt == 255)), f"{context}: non-skirt protection must use only L0/255")
            audit.check(not np.any((jacket > 0) & (nonskirt == 0) & (prev[..., 3] > 0)),
                        f"{context}: non-skirt protection omits visible coat protection")
        region = skirt > 0
        identical = np.array_equal(old[..., 3], new[..., 3]) and np.array_equal(prev[..., 3], new[..., 3])
        alpha_ok &= identical
        audit.check(identical and row.get("alpha_pixel_identical") is True, f"{context}: alpha changed")
        alpha_sha = hashlib.sha256(old[..., 3].tobytes()).hexdigest()
        audit.check(row.get("alpha_sha256") == alpha_sha, f"{context}: alpha hash mismatch")
        changed = np.any(old[..., :3] != new[..., :3], axis=2)
        revised = np.any(prev[..., :3] != new[..., :3], axis=2)
        counts = {"skirt_edit_pixels": int(revised.sum()), "changed_rgb_pixels": int(changed.sum()),
                  "changed_rgb_pixels_at_alpha_zero": int(np.count_nonzero((changed | revised) & (old[..., 3] == 0))),
                  "non_skirt_changed_pixels": int(np.count_nonzero(revised & ~region)),
                  "coat_changed_pixels": int(np.count_nonzero(revised & (jacket > 0))),
                  "applied_mask_vs_rgb_change_mismatch_pixels": int(np.count_nonzero((applied != 0) != changed)),
                  "gold_stripe_source_pixels": gold_count(prev, region),
                  "main_gold_pixels_in_skirt": gold_count(old, region),
                  "remaining_gold_pixels_in_skirt": gold_count(new, region),
                  "nonskirt_protected_changed_pixels": int(np.count_nonzero(revised & (nonskirt > 0))),
                  "nonskirt_skirt_eligibility_overlap_pixels": int(np.count_nonzero(region & (nonskirt > 0)))}
        if revision == 4:
            audit.check(counts["nonskirt_protected_changed_pixels"] == 0
                        and row.get("nonskirt_protected_rgb_pixel_identical") is True
                        and row.get("nonskirt_protected_changed_pixels") == 0,
                        f"{context}: protected non-skirt RGB differs from v1 or its recorded count")
            audit.check(counts["nonskirt_skirt_eligibility_overlap_pixels"] == 0,
                        f"{context}: non-skirt protection overlaps nonzero skirt eligibility")
        audit.check(counts["non_skirt_changed_pixels"] == 0 and row.get("non_skirt_rgb_pixel_identical") is True,
                    f"{context}: v1 exterior RGB changed")
        audit.check(counts["coat_changed_pixels"] == 0 and row.get("jacket_rgb_pixel_identical") is True,
                    f"{context}: protected jacket RGB differs from v1")
        audit.check(counts["changed_rgb_pixels_at_alpha_zero"] == 0 and row.get("transparent_rgb_unchanged") is True,
                    f"{context}: transparent RGB changed")
        audit.check(int(applied.max()) <= 9, f"{context}: applied label outside 0–9")
        audit.check(counts["applied_mask_vs_rgb_change_mismatch_pixels"] == 0, f"{context}: applied labels differ from main-to-v{revision} RGB changes")
        for field in ("skirt_edit_pixels", "gold_stripe_source_pixels", "remaining_gold_pixels_in_skirt"):
            audit.check(row.get(field) == counts[field], f"{context}: recorded {field} differs from recomputation")
        if "changed_rgb_pixels" in row:
            audit.check(row["changed_rgb_pixels"] == counts["changed_rgb_pixels"], f"{context}: changed RGB count mismatch")
        if int(applied.max()) <= 9:
            label_counts += np.bincount(applied.ravel(), minlength=10)
        for key, value in counts.items():
            totals[key] += value
        details.append({"frame": n, "time_sec": t, "source_rgba_sha256": hashes["main"],
                        "previous_sample_rgba_sha256": hashes["previous"], "sample_rgba_sha256": hashes["new"],
                        "skirt_mask_sha256": hashes["skirt"], "applied_mask_sha256": hashes["applied"],
                        "jacket_protection_sha256": hashes["jacket"],
                        **({"nonskirt_protection_sha256": hashes["nonskirt"],
                            "nonskirt_protected_rgb_pixel_identical": counts["nonskirt_protected_changed_pixels"] == 0,
                            "inherited_v3_skirt_mask_sha256": hashes["inherited_skirt"],
                            "inherited_v3_jacket_protection_sha256": hashes["inherited_jacket"]} if revision == 4 else {}),
                        "alpha_sha256": alpha_sha, "alpha_pixel_identical": identical,
                        "non_skirt_rgb_pixel_identical": counts["non_skirt_changed_pixels"] == 0,
                        "jacket_rgb_pixel_identical": counts["coat_changed_pixels"] == 0, **counts})
        if n % 30 == 0 or n == FRAMES_PER_CLIP:
            print(f"{cid}: {n}/121 main/v1/v{revision} PNGs and masks checked", flush=True)
    audit.check(all(b > a for a, b in zip(pts, pts[1:])), f"{cid}: source PTS must increase")
    videos = {key: video_check(audit, rooted_path(sample, clip[key]), meta.get(key + "_validation"), pts, key == "alpha_video")
              for key in ("alpha_video", "comparison_video")}
    return {"id": cid, "frame_count": len(details), "status": meta["status"], "metadata_sha256": meta_sha,
            "base_metadata_sha256": base_sha, "previous_sample_metadata_sha256": previous_sha,
            "original_metadata_sha256": comparison_sha,
            "source_video_sha256": source_video_sha, "reference_sha256": reference_sha,
            "palette_sha256": palette_sha, "mask_code_sha256": code_sha, "mask_config_sha256": config_sha,
            **({"fold_colour_code_source_project_relative": meta["fold_colour_code_source_project_relative"],
                "fold_colour_code_sha256": fold_colour_sha} if revision >= 3 else {}),
            **({"inherited_mask_code_source_project_relative": meta["inherited_mask_code_source_project_relative"],
                "inherited_mask_code_sha256": inherited_code_sha} if revision == 4 else {}),
            "canvas_size": list(CANVAS), "alpha_pixel_identical_all_frames": alpha_ok,
            "skirt_mask_mode": "L", "jacket_protection_mask_mode": "L", "jacket_protection_mask_values": [0, 255],
            "jacket_rgb_pixel_identical_all_frames": totals["coat_changed_pixels"] == 0,
            **({"nonskirt_protection_mask_mode": "L", "nonskirt_protection_mask_values": [0, 255],
                "nonskirt_protected_rgb_pixel_identical_all_frames": totals["nonskirt_protected_changed_pixels"] == 0} if revision == 4 else {}),
            "applied_mask_mode": "P", "applied_mask_label_pixel_counts": label_counts.tolist(),
            "gold_count_rule": GOLD_RULE, "gold_source": "v1 sample RGB inside current saved skirt support",
            "gold_removal_status": "no_detectable_warm_gold" if totals["remaining_gold_pixels_in_skirt"] == 0 else "residual_pixels_recorded",
            **totals, "video_validation": videos, "review_page_count": len(pages), "review_pages": pages,
            "waist_review_frame_count": len(waist_rows), "waist_review_page_count": len(waist_pages),
            "waist_review_pages": waist_pages,
            **({"boundary_review": boundary_review, "boundary_review_frame_count": 121,
                "boundary_review_page_count": 22} if revision == 4 else {}), "frames": details}


def manual_check(audit: Audit, sample: Path, paths: list[str], index_sha: str, clips: list[dict],
                 revision: int = 2) -> list[dict]:
    found = [rooted_path(sample, p) for p in paths] if paths else sorted((sample / "审阅").glob("人工复核_*.json"))
    by_id, results, ids = {c["id"]: c for c in clips}, [], []
    for path in found:
        sha, data = audit.digest(path), read_json(path)
        cid = data.get("clip_id")
        ids.append(cid)
        if cid not in by_id:
            raise ValueError(f"Unknown manual-review clip: {path}")
        current = by_id[cid]
        audit.check("passed" in str(data.get("status", "")) and "pending_user_confirmation" in str(data.get("status", "")),
                    f"{cid}: manual review must pass while awaiting user confirmation")
        audit.check(data.get("user_confirmation") == "pending", f"{cid}: manual review cannot claim user approval")
        audit.check(data.get("reviewed_frame_count") == 121 and data.get("reviewed_frame_range") == [1, 121], f"{cid}: incomplete manual-review range")
        audit.check(data.get("sample_index_sha256") == index_sha and data.get("metadata_sha256") == current.get("metadata_sha256"),
                    f"{cid}: stale manual-review metadata/index")
        pages = data.get("reviewed_pages", [])
        expected_pages = current.get("review_pages", [])
        audit.check(len(pages) == len(expected_pages), f"{cid}: incomplete manual-review pages")
        for page, expected in zip(pages, expected_pages):
            for field in ("page", "start_frame", "end_frame", "frame_count", "path", "sha256"):
                audit.check(page.get(field) == expected.get(field), f"{cid}: manual page {field} differs")
        audit.check(data.get("reviewed_waist_frame_count") == FRAMES_PER_CLIP,
                    f"{cid}: incomplete manual waist-review frame count")
        waist_pages = ordered_rows(data.get("waist_reviewed_pages"), "page", WAIST_PAGE_NUMBERS,
                                  f"{cid} manual waist pages")
        expected_waist_pages = current.get("waist_review_pages", [])
        audit.check(len(waist_pages) == len(expected_waist_pages), f"{cid}: incomplete manual waist-review pages")
        for page, expected in zip(waist_pages, expected_waist_pages):
            for field in ("page", "start_frame", "end_frame", "path", "sha256"):
                audit.check(page.get(field) == expected.get(field), f"{cid}: manual waist page {field} differs")
        boundary_pages = []
        if revision == 4:
            audit.check(data.get("reviewed_boundary_frame_count") == FRAMES_PER_CLIP,
                        f"{cid}: manual boundary review must cover all 121 unique frames")
            supplied = data.get("boundary_reviewed_pages")
            if not isinstance(supplied, list):
                raise ValueError(f"{cid}: manual boundary_reviewed_pages must be a list of 22 bound pages")
            expected_boundary = []
            regions = current.get("boundary_review", {}).get("regions", {})
            for region in ("upper", "lower"):
                for expected in regions.get(region, {}).get("pages", []):
                    expected_boundary.append(dict(expected, region=region))
            audit.check(len(expected_boundary) == 22 and len(supplied) == 22,
                        f"{cid}: manual boundary review needs 11 upper and 11 lower pages")
            for page, expected in zip(supplied, expected_boundary):
                if not isinstance(page, dict):
                    raise ValueError(f"{cid}: manual boundary page must be an object")
                for field in ("region", "page", "start_frame", "end_frame", "path", "sha256"):
                    audit.check(page.get(field) == expected.get(field),
                                f"{cid}: manual boundary page {field} differs from current high-resolution proof")
            boundary_pages = supplied
        results.append({"clip_id": cid, "path": path.relative_to(sample).as_posix(), "sha256": sha,
                        "status": data.get("status"), "reviewed_frame_count": data.get("reviewed_frame_count"),
                        "reviewed_waist_frame_count": data.get("reviewed_waist_frame_count"),
                        "waist_reviewed_page_count": len(waist_pages),
                        **({"reviewed_boundary_frame_count": data.get("reviewed_boundary_frame_count"),
                            "boundary_reviewed_page_count": len(boundary_pages)} if revision == 4 else {}),
                        "binding_validation": "checked"})
    audit.check(sorted(ids) == sorted(EXPECTED_IDS), "Require exactly one strict 121-frame manual-review record for each selected clip")
    return results


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--library", type=Path, default=Path("丽兹素材库"))
    ap.add_argument("--sample-dir", default="校色样片/v2")
    ap.add_argument("--manual-review", action="append", default=[], metavar="RELATIVE_JSON")
    args = ap.parse_args()
    library, project = args.library.resolve(), Path(__file__).resolve().parent.parent
    sample = rooted_path(library, args.sample_dir)
    audit = Audit()
    report = {"version": 2, "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
              "status": "failed", "sample_status": PENDING, "user_confirmation": "pending",
              "scope": "one_shot_white_skirt_delivery_audit", "expected_frame_count": 363,
              "canvas_size": list(CANVAS), "gold_count_rule": GOLD_RULE, "clips": [], "manual_reviews": [],
              "limitations": ["暖黄金纹按固定HSV阈值逐帧重算，残留像素如有则按片和帧明确记录；不证明结构已恢复为四视图同款。",
                              "白裙与淡紫阴影的观感由当前全帧人工复核记录负责；本脚本不要求全裙RGB为255，也不沿用v1保金或L误差限制。"]}
    try:
        index_path, review_path, source_path = sample / "样片索引.json", sample / "审阅" / "manifest.json", library / "索引" / "manifest.json"
        index_sha, review_sha, source_sha = (audit.digest(p) for p in (index_path, review_path, source_path))
        index, review, source = (read_json(p) for p in (index_path, review_path, source_path))
        waist_path = sample / "审阅" / "腰部manifest.json"
        waist_sha, waist = audit.digest(waist_path), read_json(waist_path)
        revision = index.get("version")
        audit.check(revision in (2, 3, 4) and index.get("status") == PENDING, "Expected version 2, 3 or 4 pending-confirmation index")
        if revision not in (2, 3, 4):
            raise ValueError("Unsupported white-skirt sample revision")
        report["version"] = revision
        audit.check(review.get("sample_index_sha256") == index_sha and review.get("frame_pair_count") == 363, "Review manifest stale or incomplete")
        if revision >= 3:
            audit.check(review.get("version") == revision and review.get("pair_order") == f"left v{revision-1}, right v{revision}",
                        f"Expected version {revision} whole-frame review: left v{revision-1}, right v{revision}")
        clips = ordered_rows(index.get("clips"), "id", list(EXPECTED_IDS), "sample clips")
        reviews = ordered_rows(review.get("clips"), "id", list(EXPECTED_IDS), "review clips")
        audit.check(waist.get("version") == revision and waist.get("pair_order") == f"left v1, right v{revision}"
                    and waist.get("frame_pair_count") == EXPECTED_FRAME_COUNT, "Waist review manifest stale or incomplete")
        waist_reviews = ordered_rows(waist.get("clips"), "id", list(EXPECTED_IDS), "waist review clips")
        source_by_id = {cid: [c for c in source.get("clips", []) if c.get("id") == cid] for cid in EXPECTED_IDS}
        if any(len(v) != 1 for v in source_by_id.values()):
            raise ValueError("Source manifest missing or duplicating selected clips")
        reference_sha = audit.hash_matches(rooted_path(sample, index["reference"]), review.get("reference_sha256"), "reference")
        html_sha = audit.digest(sample / "index.html")
        report["inputs"] = {"sample_index_sha256": index_sha, "review_manifest_sha256": review_sha,
                            "waist_manifest_sha256": waist_sha, "source_manifest_sha256": source_sha,
                            "reference_sha256": reference_sha, "html_sha256": html_sha}
        for clip, reviewed, waist_review in zip(clips, reviews, waist_reviews):
            before = len(audit.errors)
            try:
                result = audit_clip(audit, library, sample, project, clip, reviewed, source_by_id[clip["id"]][0], reference_sha, waist_review, revision)
                result["audit_status"] = "pass" if len(audit.errors) == before else "failed"
                report["clips"].append(result)
            except Exception as exc:
                audit.errors.append(f"{clip['id']}: {type(exc).__name__}: {exc}")
                report["clips"].append({"id": clip["id"], "frame_count": 0, "audit_status": "failed", "error": str(exc)})
        audit.check(review.get("page_count") == sum(len(c.get("pages", [])) for c in reviews), "Review page total differs")
        report["browser_validation"] = browser_check(audit, sample, index_sha)
        browser = report["browser_validation"]["record"]
        for field, expected in (("sample_index_sha256", index_sha), ("review_manifest_sha256", review_sha)):
            audit.check(browser.get(field) == expected, f"Browser verification missing/current {field}")
        audit.check(browser.get("html_sha256", browser.get("index_html_sha256")) == html_sha, "Browser HTML hash stale or missing")
        if revision >= 4:
            browser_clips = ordered_rows(browser.get("clips"), "id", list(EXPECTED_IDS), "browser clips")
            for item in browser_clips:
                label = item["id"]
                audit.check(item.get("high_resolution_boundary_pages") == 22,
                            f"{label}: browser must decode all 22 high-resolution boundary pages")
                readout = item.get("video_frame_readout", {})
                audit.check(isinstance(readout, dict) and readout.get("clip_id") == label,
                            f"{label}: video frame readout missing clip identity")
                if not isinstance(readout, dict):
                    continue
                audit.check(readout.get("seek_frame") == 13 and readout.get("paused") is True
                            and abs(numeric(readout.get("seek_time"), label) - .5) <= .0006,
                            f"{label}: paused 0.5-second video must show frame 13")
                audit.check(readout.get("playback_updates") is True and readout.get("png_slider_independent") is True
                            and numeric(readout.get("play_frame"), label) > 13,
                            f"{label}: video frame display must update without moving the PNG slider")
                if readout.get("frame_callback_supported") is True:
                    audit.check(readout.get("update_method") == "requestVideoFrameCallback",
                                f"{label}: video display did not use supported frame callbacks")
        report["manual_reviews"] = manual_check(audit, sample, args.manual_review, index_sha, report["clips"], revision)
    except Exception as exc:
        audit.errors.append(f"{type(exc).__name__}: {exc}")
    audit.check_stable()
    total = sum(c.get("frame_count", 0) for c in report["clips"])
    audit.check(total == EXPECTED_FRAME_COUNT, f"Expected 363 checked frames, got {total}")
    report["summary"] = {"checked_frame_count": total, "clip_count": len(report["clips"]),
                         "alpha_pixel_identical_all_frames": total == 363 and all(c.get("alpha_pixel_identical_all_frames") for c in report["clips"]),
                         "non_skirt_changed_pixels": sum(c.get("non_skirt_changed_pixels", 0) for c in report["clips"]),
                         "coat_changed_pixels": sum(c.get("coat_changed_pixels", 0) for c in report["clips"]),
                         "nonskirt_protected_changed_pixels": sum(c.get("nonskirt_protected_changed_pixels", 0) for c in report["clips"]),
                         "nonskirt_skirt_eligibility_overlap_pixels": sum(c.get("nonskirt_skirt_eligibility_overlap_pixels", 0) for c in report["clips"]),
                         "remaining_gold_pixels_in_skirt": sum(c.get("remaining_gold_pixels_in_skirt", 0) for c in report["clips"]),
                         "review_page_count": sum(c.get("review_page_count", 0) for c in report["clips"]),
                         "waist_review_frame_count": sum(c.get("waist_review_frame_count", 0) for c in report["clips"]),
                         "waist_review_page_count": sum(c.get("waist_review_page_count", 0) for c in report["clips"]),
                         "boundary_review_page_count": sum(c.get("boundary_review_page_count", 0) for c in report["clips"]),
                         "checked_file_count": len(audit.files), "error_count": len(audit.errors)}
    report["errors"], report["status"] = audit.errors, "pass" if not audit.errors else "failed"
    output = sample / "审阅" / "交付核验.json"
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    print(f"White-skirt delivery audit {report['status']}: {total}/363 frames, {len(audit.errors)} errors", flush=True)
    print(output, flush=True)
    for error in audit.errors[:20]:
        print("ERROR:", error, file=sys.stderr)
    return 0 if not audit.errors else 1


if __name__ == "__main__":
    sys.exit(main())
