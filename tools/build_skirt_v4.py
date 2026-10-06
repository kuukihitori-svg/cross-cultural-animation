"""Export local boundary corrections over the preserved v3 skirt treatment.

RGB is graded from v1; whole-frame/video review compares v3 with v4. Inputs in
main/v1/v2/v3 are read-only. New non-skirt protection is delivered as L0/255
masks and independently checked against v1 RGB. Draft mode writes caches only.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
from datetime import datetime, timezone
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

from grade_colour_samples import comparison, union_crop, encode_comparison, LABEL_COLOURS
from grade_white_skirt_samples import gold
from matte_characters import make_alpha_webm
from skirt_fold_colour_v3 import whiten_fold_layers

IDS = ("LZ001", "LZ009", "LZ014")
DRAFT_FRAMES = (1, 30, 31, 45, 60, 61, 90, 91, 105, 106, 121)


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def read(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def write(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def initialize(library: Path) -> Path:
    """Create missing v4 scaffold files without replacing existing v4 work."""
    sample, baseline = library / "校色样片/v4", library / "校色样片/v3"
    sample.mkdir(parents=True, exist_ok=True)
    reference = sample / "参考"
    reference.mkdir(parents=True, exist_ok=True)
    for name in ("原始四视图.png", "色彩锚点.json"):
        dest = reference / name
        if not dest.exists():
            shutil.copy2(baseline / "参考" / name, dest)
    config = sample / "裙子蒙版配置.json"
    if not config.exists():
        shutil.copy2(baseline / "裙子蒙版配置.json", config)
    index_path = sample / "样片索引.json"
    if not index_path.exists():
        old = read(baseline / "样片索引.json")
        if old.get("version") != 3 or [c["id"] for c in old["clips"]] != list(IDS):
            raise ValueError("Expected complete v3 index in LZ001/LZ009/LZ014 order")
        clips = []
        for c in old["clips"]:
            cid = c["id"]
            clips.append({"id": cid, "short_name": c["short_name"], "frame_count": 121,
                          "duration_sec": c["duration_sec"],
                          "frames": [{"frame": f["frame"], "time_sec": f["time_sec"]} for f in c["frames"]],
                          "rgba_directory": f"人物透明序列/{cid}", "alpha_video": f"视频/{cid}_校色.webm",
                          "comparison_video": f"视频/{cid}_对照.mp4",
                          "notes": ["v4 目录初稿：待导出局部边界修正并完成逐帧审阅。"],
                          "review_status": "export_and_full_frame_visual_review_pending",
                          "manual_review_record": f"审阅/人工复核_{cid[2:]}.json"})
        write(index_path, {"version": 4, "status": "sample_pending_user_confirmation",
                           "export_state": "draft_waiting_for_all_clips", "reference": "参考/原始四视图.png",
                           "clips": clips})
    return sample


def compare(before, after, crop, cid, n, time):
    view = comparison(before, after, crop, cid, n, time)
    d = ImageDraw.Draw(view)
    d.rectangle((0, 0, 1023, 39), fill=(248, 249, 252))
    font = ImageFont.truetype("C:/Windows/Fonts/msyh.ttc", 19)
    d.text((16, 8), "v3 连续边界与褶皱", font=font, fill=(48, 39, 63))
    d.text((525, 8), "v4 局部边界矫正", font=font, fill=(48, 39, 63))
    d.text((795, 8), f"{cid} #{n:03d}", font=font, fill=(70, 55, 86))
    return view


def local_array(value, roi: tuple, canvas_shape: tuple, label: str) -> np.ndarray:
    arr = np.asarray(value)
    expected = (roi[3] - roi[1], roi[2] - roi[0])
    if arr.shape == canvas_shape:
        arr = arr[roi[1]:roi[3], roi[0]:roi[2]]
    if arr.shape != expected:
        raise ValueError(f"{label}: expected ROI {expected} or canvas {canvas_shape}, got {arr.shape}")
    if not np.isfinite(arr).all():
        raise ValueError(f"{label}: mask has nonfinite values")
    return arr


def process(library: Path, cid: str, draft_only: bool = False):
    # The new boundary entry point may be created after this scaffold; --help
    # and --init-only remain usable without importing a missing engine.
    from skirt_boundary_v4 import build_boundary_masks

    sample = initialize(library)
    previous, baseline = library / "校色样片/v1", library / "校色样片/v3"
    main = library / "人物透明序列" / cid
    pdir, bdir = previous / "人物透明序列" / cid, baseline / "人物透明序列" / cid
    source = next(c for c in read(library / "索引/manifest.json")["clips"] if c["id"] == cid)
    oldclip = next(c for c in read(baseline / "样片索引.json")["clips"] if c["id"] == cid)
    bmeta, pmeta, oldmeta = read(main / "metadata.json"), read(pdir / "metadata.json"), read(bdir / "metadata.json")
    crop = union_crop(bmeta)
    engines = {name: Path(__file__).with_name(name) for name in
               ("skirt_boundary_v4.py", "skirt_temporal_v3.py", "skirt_fold_colour_v3.py")}
    engine_hashes = {name: sha(path) for name, path in engines.items()}
    cfg = sample / "局部边界矫正.json"
    if not cfg.is_file():
        raise ValueError(f"Missing explicit local boundary configuration: {cfg}")
    config_sha = sha(cfg)
    numbers = list(DRAFT_FRAMES) if draft_only else list(range(1, 122))
    masks = build_boundary_masks(library, cid, sample / ".cache/masks" / cid,
                                 frame_numbers=numbers, progress=lambda text: print(text, flush=True))
    if [int(row["frame"]) for row in masks] != numbers:
        raise ValueError(f"{cid}: boundary engine returned incomplete or unordered requested frames")
    source_frames = {int(f["frame"]): f for f in source["frames"]}
    rows, drafts = [], []
    out = sample / "人物透明序列" / cid
    previews = sample / (".cache/draft_previews" if draft_only else "预览")
    previews.mkdir(parents=True, exist_ok=True)
    for row in masks:
        n = int(row["frame"])
        f = source_frames[n]
        name = f"frame_{n:06d}.png"
        a = np.array(Image.open(pdir / name).convert("RGBA"))
        roi = tuple(map(int, row["roi_xyxy"]))
        x0, y0, x1, y1 = roi
        if not (0 <= x0 < x1 <= a.shape[1] and 0 <= y0 < y1 <= a.shape[0]):
            raise ValueError(f"{cid} #{n}: ROI exceeds unchanged canvas")
        sl = np.s_[y0:y1, x0:x1]
        shape = a.shape[:2]
        eligible = np.clip(local_array(row["skirt"], roi, shape, "skirt").astype(np.float32), 0, 1).copy()
        coat = local_array(row["protected_jacket"], roi, shape, "coat") > .5
        extra = local_array(row["extra_protection"], roi, shape, "extra protection") > .02
        nonskirt = coat | extra
        if row.get("protected_nonskirt") is not None:
            protection = local_array(row["protected_nonskirt"], roi, shape, "non-skirt protection")
            if not np.all((protection == 0) | (protection == 1) | (protection == 255)):
                raise ValueError(f"{cid} #{n}: protected_nonskirt must be binary 0/1 or 0/255")
            nonskirt |= protection > 0
        nonskirt &= a[sl][..., 3] > 0
        eligible[nonskirt | (a[sl][..., 3] == 0)] = 0
        eligibility = np.rint(eligible * 255).astype(np.uint8)
        eligible = eligibility.astype(np.float32) / 255
        inner = np.minimum(local_array(row["inner"], roi, shape, "inner").astype(np.float32), eligible)
        rgb, stats, ridge, erased = whiten_fold_layers(a[sl][..., :3], a[sl][..., 3], eligible, inner,
                                                      oldmeta["tone_source_L_range"],
                                                      decoration_support=row.get("decoration_support"))
        result = a.copy()
        result[sl][..., :3] = rgb
        edited = np.any(result[..., :3] != a[..., :3], axis=-1)
        full_eligible = np.zeros(shape, np.uint8)
        full_coat = np.zeros(shape, np.uint8)
        full_nonskirt = np.zeros(shape, np.uint8)
        full_eligible[sl] = eligibility
        full_coat[sl] = coat.astype(np.uint8) * 255
        full_nonskirt[sl] = nonskirt.astype(np.uint8) * 255
        assert not np.any(edited & (full_eligible == 0)), "v1 exterior RGB changed"
        assert not np.any(edited & (full_coat > 0)), "Protected coat RGB changed"
        protected_changed = int(np.count_nonzero(edited & (full_nonskirt > 0)))
        assert protected_changed == 0, "Protected non-skirt RGB changed"
        assert np.array_equal(result[..., 3], a[..., 3]), "Alpha changed"
        assert not np.any(edited & (a[..., 3] == 0)), "Transparent RGB changed"
        previous_view = Image.open(bdir / name).convert("RGBA")
        view = compare(previous_view, Image.fromarray(result), crop, cid, n, f["time_sec"])
        if draft_only or n in (1, 30, 31, 45, 57, 60, 61, 90, 91, 105, 106, 121):
            view.save(previews / f"{cid}_{n:06d}_对照.jpg", quality=95, subsampling=0)
        if draft_only:
            rgba_path = sample / ".cache/draft_rgba" / cid / name
            mask_path = sample / ".cache/draft_nonskirt" / cid / name
            rgba_path.parent.mkdir(parents=True, exist_ok=True)
            mask_path.parent.mkdir(parents=True, exist_ok=True)
            Image.fromarray(result).save(rgba_path, compress_level=6)
            Image.fromarray(full_nonskirt).save(mask_path, compress_level=9)
            drafts.append({"frame": n, "time_sec": f["time_sec"], "source_v1_sha256": sha(pdir / name),
                           "comparison_v3_sha256": sha(bdir / name), "draft_rgba_sha256": sha(rgba_path),
                           "nonskirt_protection_sha256": sha(mask_path), "nonskirt_protected_changed_pixels": 0,
                           "fold_diagnostics": stats, "mask_diagnostics": row.get("diagnostic", {})})
            print(cid, n, "draft boundary; folds", stats["ridge_pixels_gt_5"], flush=True)
            continue
        out.mkdir(parents=True, exist_ok=True)
        Image.fromarray(result).save(out / name, compress_level=6)
        for directory, arr in (("裙子蒙版", full_eligible), ("上衣保护蒙版", full_coat), ("非裙保护蒙版", full_nonskirt)):
            dest = sample / directory / cid
            dest.mkdir(parents=True, exist_ok=True)
            Image.fromarray(arr).save(dest / name, compress_level=9)
        original = np.array(Image.open(main / name).convert("RGBA"))
        changed = np.any(original[..., :3] != result[..., :3], axis=-1)
        labels = np.array(Image.open(previous / "应用蒙版" / cid / name))
        labels[edited] = 5
        labels[~changed] = 0
        label_im = Image.fromarray(labels).convert("P")
        palette = [v for col in LABEL_COLOURS for v in col]
        label_im.putpalette(palette + [0] * (768-len(palette)))
        dest = sample / "应用蒙版" / cid
        dest.mkdir(parents=True, exist_ok=True)
        label_im.save(dest / name, compress_level=9, transparency=0)
        cache = sample / ".cache/comparison" / cid
        cache.mkdir(parents=True, exist_ok=True)
        view.save(cache / name.replace(".png", ".jpg"), quality=95, subsampling=0)
        source_gold = int((gold(a[sl][..., :3]) & (eligibility > 0)).sum())
        remaining_gold = int((gold(rgb) & (eligibility > 0)).sum())
        assert remaining_gold == 0, "Warm decoration remains inside eligible cloth"
        diag = dict(row.get("diagnostic", {}), roi_xyxy=list(roi), tone_source_L_range=oldmeta["tone_source_L_range"])
        rows.append({"frame": n, "time_sec": f["time_sec"], "source_rgba_sha256": sha(main / name),
                     "previous_sample_rgba_sha256": sha(pdir / name), "comparison_baseline_rgba_sha256": sha(bdir / name),
                     "sample_rgba_sha256": sha(out / name), "alpha_sha256": hashlib.sha256(a[..., 3].tobytes()).hexdigest(),
                     "alpha_pixel_identical": True, "changed_rgb_pixels": int(changed.sum()),
                     "skirt_mask_sha256": sha(sample / "裙子蒙版" / cid / name), "applied_mask_sha256": sha(dest / name),
                     "jacket_protection_sha256": sha(sample / "上衣保护蒙版" / cid / name), "jacket_rgb_pixel_identical": True,
                     "nonskirt_protection_sha256": sha(sample / "非裙保护蒙版" / cid / name),
                     "nonskirt_protected_rgb_pixel_identical": True, "nonskirt_protected_changed_pixels": protected_changed,
                     "skirt_edit_pixels": int(edited.sum()), "gold_stripe_source_pixels": source_gold,
                     "remaining_gold_pixels_in_skirt": remaining_gold, "inpainted_decoration_pixels": int((erased > 0).sum()),
                     "non_skirt_rgb_pixel_identical": True, "transparent_rgb_unchanged": True,
                     "fold_diagnostics": stats, "mask_diagnostics": diag})
        if n % 30 == 0 or n == 121:
            print(cid, n, "/121 v4 local boundaries exported", flush=True)
    assert all(sha(path) == engine_hashes[name] for name, path in engines.items()), "Engine changed during export"
    assert sha(cfg) == config_sha, "Boundary corrections changed during export"
    if draft_only:
        write(previews / f"{cid}_manifest.json", {"version": 4, "status": "draft_cache_only", "clip_id": cid,
                                                "engine_sha256": engine_hashes, "mask_config_sha256": config_sha,
                                                "frame_count": len(drafts), "frames": drafts})
        return
    runtime = dict(source, source_path=str((library / source["original_path"]).resolve()))
    webm = sample / "视频" / f"{cid}_校色.webm"
    video_check = make_alpha_webm(sample, runtime, webm)
    mp4, compare_check = encode_comparison(sample, library, source)
    notes = ["对袖口、腰线、膝与靴口相邻裙布作明确局部边界矫正，保留 v3 褶皱和白裙色调。",
             "非裙保护蒙版另存；保护区 RGB 与 v1 逐像素一致，裙外、透明度、位置、尺寸和动作均保留。",
             "视频与整身 PNG 对照：左 v3、右 v4；腰部近景：左 v1 实际衣料、右 v4。",
             "仍为待用户确认样片，须完成全帧高清局部与整体复核。"]
    meta = {"version": 4, "operation": "explicit_local_skirt_boundary_corrections", "clip_id": cid,
            "status": "sample_pending_user_confirmation", "completed_at": datetime.now(timezone.utc).isoformat(),
            "base_export_completed_at": bmeta["completed_at"], "base_metadata_sha256": sha(main / "metadata.json"),
            "previous_sample_metadata_sha256": sha(pdir / "metadata.json"),
            "comparison_baseline_metadata_sha256": sha(bdir / "metadata.json"),
            "reference_sha256": sha(sample / "参考/原始四视图.png"), "palette_sha256": sha(sample / "参考/色彩锚点.json"),
            "mask_code_source_project_relative": "tools/skirt_boundary_v4.py", "mask_code_sha256": engine_hashes["skirt_boundary_v4.py"],
            "inherited_mask_code_source_project_relative": "tools/skirt_temporal_v3.py",
            "inherited_mask_code_sha256": engine_hashes["skirt_temporal_v3.py"],
            "fold_colour_code_source_project_relative": "tools/skirt_fold_colour_v3.py",
            "fold_colour_code_sha256": engine_hashes["skirt_fold_colour_v3.py"],
            "mask_config_source": "局部边界矫正.json", "mask_config_sha256": config_sha,
            "frame_count": 121, "transform": bmeta["transform"], "comparison_fixed_crop_bbox": list(crop),
            "tone_source_L_range": oldmeta["tone_source_L_range"], "frames": rows,
            "alpha_pixel_identical_all_frames": True, "nonskirt_protected_rgb_pixel_identical_all_frames": True,
            "nonskirt_protection_mask_mode": "L", "nonskirt_protection_mask_values": [0, 255],
            "notes": notes, "applied_mask_labels": pmeta["applied_mask_labels"],
            "alpha_video_validation": video_check, "comparison_video_validation": compare_check,
            "review_status": "see_bound_full_frame_manual_review_record", "manual_review_record": f"审阅/人工复核_{cid[2:]}.json"}
    write(out / "metadata.json", meta)
    record = {"id": cid, "short_name": oldclip["short_name"], "frame_count": 121, "duration_sec": source["duration_sec"],
              "frames": [{"frame": f["frame"], "time_sec": f["time_sec"]} for f in source["frames"]],
              "rgba_directory": out.relative_to(sample).as_posix(), "alpha_video": webm.relative_to(sample).as_posix(),
              "comparison_video": mp4, "notes": notes, "review_status": meta["review_status"],
              "manual_review_record": meta["manual_review_record"]}
    write(sample / ".cache/completed_clips" / f"{cid}.json", record)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--library", type=Path, default=Path("丽兹素材库"))
    ap.add_argument("--ids", nargs="+", choices=IDS, default=list(IDS))
    ap.add_argument("--draft-only", action="store_true", help="Process 11 selected frames; write previews/PNG only in .cache")
    ap.add_argument("--init-only", action="store_true", help="Create missing v4 reference/config/index scaffold and stop")
    args = ap.parse_args()
    cv2.setNumThreads(2)
    library = args.library.resolve()
    sample = initialize(library)
    if args.init_only:
        print(sample, flush=True)
        return
    if len(set(args.ids)) != len(args.ids):
        raise ValueError("Duplicate clip IDs")
    for cid in args.ids:
        process(library, cid, args.draft_only)


if __name__ == "__main__":
    main()
