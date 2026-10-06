#!/usr/bin/env python3
"""Compare saved masks of revision 3/4 with the preceding sample using v1 flow.

Writes only the selected new sample's 审阅/时序稳定性.json and six diagnostic
images. The RGB colour-strip diagnostic is reported separately from mask
stability: restored folds and changed material coverage can increase it.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

IDS = ("LZ001", "LZ009", "LZ014")
NUMBERS = list(range(1, 122))
MASK_DIRS = {"skirt": "裙子蒙版", "jacket": "上衣保护蒙版"}
FLOW_ERROR_LIMIT = 1.5


def read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8-sig"))


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def under(root: Path, relative: str) -> Path:
    p = Path(relative)
    if p.is_absolute() or ".." in p.parts:
        raise ValueError(f"Path must stay under its root: {relative}")
    result = (root / p).resolve()
    if not result.is_relative_to(root.resolve()):
        raise ValueError(f"Path outside its root: {relative}")
    return result


def bind(path: Path, expected: str | None, context: str, errors: list,
         snapshots: dict) -> str:
    before = path.stat()
    digest = sha256(path)
    after = path.stat()
    signature = (after.st_size, after.st_mtime_ns)
    if (before.st_size, before.st_mtime_ns) != signature:
        errors.append(f"{context}: file changed during hashing")
    snapshots[str(path)] = signature
    if expected is not None and expected != digest:
        errors.append(f"{context}: declared SHA256 differs")
    return digest


def fixed_roi(config: dict, transform: dict, cid: str) -> tuple[int, int, int, int]:
    """Match the original v2 diagnosis ROI without using revised mask geometry."""
    clip = config["clips"][cid]
    extension = float(clip["rear_hem_extension_source_px"])
    waist = float(clip.get("waist_extension_source_px", 8.))
    polygons = []
    for key in clip["keyframes"].values():
        for polygon in key["skirt"]:
            p = np.asarray(polygon, np.float32).copy()
            lo, hi = float(p[:, 1].min()), float(p[:, 1].max())
            p[:, 1] += extension * np.clip((p[:, 1] - (lo + .65 * (hi - lo))) /
                                          max(.35 * (hi - lo), 1), 0, 1)
            p[p[:, 1] <= lo + 4, 1] -= waist
            polygons.append(p * float(transform["scale"]) + np.asarray(transform["translation"], np.float32))
    pts = np.concatenate(polygons)
    x0, y0 = np.floor(pts.min(axis=0)).astype(int) - 18
    x1, y1 = np.ceil(pts.max(axis=0)).astype(int) + 19
    w, h = transform["canvas_size"]
    return int(max(0, x0)), int(max(0, y0)), int(min(w, x1)), int(min(h, y1))


def read_crop(path: Path, roi: tuple, canvas: tuple, mask: bool = False) -> np.ndarray:
    with Image.open(path) as im:
        if im.format != "PNG" or im.size != canvas or im.mode != ("L" if mask else "RGBA"):
            raise ValueError(f"Unexpected canvas, PNG mode or format: {path}")
        return np.asarray(im.crop(roi)).copy()


def gray(rgba: np.ndarray) -> np.ndarray:
    value = cv2.cvtColor(rgba[..., :3], cv2.COLOR_RGB2GRAY)
    return np.rint(value * (rgba[..., 3].astype(np.float32) / 255)).astype(np.uint8)


def flow_pair(previous: np.ndarray, current: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    dis = cv2.DISOpticalFlow_create(cv2.DISOPTICAL_FLOW_PRESET_MEDIUM)
    dis.setFinestScale(0)
    back = dis.calc(current, previous, None)
    forward = dis.calc(previous, current, None)
    yy, xx = np.indices(current.shape, dtype=np.float32)
    mx, my = xx + back[..., 0], yy + back[..., 1]
    transported = cv2.remap(forward, mx, my, cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT)
    valid = ((np.linalg.norm(back + transported, axis=-1) < FLOW_ERROR_LIMIT) &
             (mx >= 1) & (mx < current.shape[1] - 2) &
             (my >= 1) & (my < current.shape[0] - 2))
    return back, valid


def warp(array: np.ndarray, flow: np.ndarray) -> np.ndarray:
    yy, xx = np.indices(flow.shape[:2], dtype=np.float32)
    return cv2.remap(array.astype(np.float32), xx + flow[..., 0], yy + flow[..., 1],
                     cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=0)


def edge(binary: np.ndarray) -> np.ndarray:
    return cv2.morphologyEx(binary.astype(np.uint8), cv2.MORPH_GRADIENT,
                            np.ones((3, 3), np.uint8)).astype(bool)


def mask_metrics(previous: np.ndarray, current: np.ndarray, flow: np.ndarray,
                 valid: np.ndarray, alpha: np.ndarray) -> tuple[dict, np.ndarray]:
    transported = warp(previous, flow)
    old, new = transported > .5, current > .5
    visible = valid & (alpha > 32)
    union, mismatch = (old | new) & visible, (old ^ new) & visible
    boundary = edge(new) & visible
    distance = cv2.distanceTransform((~edge(old)).astype(np.uint8), cv2.DIST_L2, 5)[boundary]
    return {
        "xor_px": int(mismatch.sum()), "union_px": int(union.sum()),
        "xor_union_rate": float(mismatch.sum() / max(1, union.sum())),
        "previous_warped_area_px": int((old & visible).sum()),
        "current_area_px": int((new & visible).sum()),
        "boundary_sample_count": int(len(distance)),
        "boundary_distance_mean_px": float(distance.mean()) if len(distance) else 0.,
        "boundary_distance_p95_px": float(np.percentile(distance, 95)) if len(distance) else 0.,
        "boundary_distance_max_px": float(distance.max()) if len(distance) else 0.,
    }, transported


def colour_metrics(previous: np.ndarray, current: np.ndarray, flow: np.ndarray,
                   band: np.ndarray) -> dict:
    # Fixed spatial smoothing reduces narrow creases; it does not remove broad
    # cloth shadows, disocclusions or material coverage changes from this metric.
    def lab(rgba):
        rgb = cv2.GaussianBlur(rgba[..., :3].astype(np.float32) / 255, (0, 0), 3.)
        return cv2.cvtColor(rgb, cv2.COLOR_RGB2LAB)
    old, new = warp(lab(previous), flow), lab(current)
    delta = new - old
    colour = np.linalg.norm(delta, axis=-1)[band]
    lightness = np.abs(delta[..., 0])[band]
    return {"band_pixel_count": int(band.sum()),
            "deltaE76_mean": float(colour.mean()) if len(colour) else None,
            "deltaE76_p95": float(np.percentile(colour, 95)) if len(colour) else None,
            "absolute_delta_L_mean": float(lightness.mean()) if len(lightness) else None,
            "absolute_delta_L_p95": float(np.percentile(lightness, 95)) if len(lightness) else None}


def improvement(old: float, new: float) -> float | None:
    return float(100 * (old - new) / old) if old > 0 else None


def summarize(rows: list[dict], baseline_label: str, sample_label: str) -> dict:
    result = {"pair_count": len(rows), "mask_metrics": {}}
    if not rows:
        return result
    for role in MASK_DIRS:
        versions = {}
        for version in (baseline_label, sample_label):
            values = [r["mask_metrics"][version][role] for r in rows]
            versions[version] = {
                "mean_xor_union_rate": float(np.mean([v["xor_union_rate"] for v in values])),
                "mean_xor_px": float(np.mean([v["xor_px"] for v in values])),
                "total_xor_px": int(sum(v["xor_px"] for v in values)),
                "total_union_px": int(sum(v["union_px"] for v in values)),
                "mean_current_area_px": float(np.mean([v["current_area_px"] for v in values])),
                "mean_pair_boundary_p95_px": float(np.mean([v["boundary_distance_p95_px"] for v in values])),
                "maximum_pair_boundary_p95_px": float(max(v["boundary_distance_p95_px"] for v in values)),
            }
        old, new = versions[baseline_label], versions[sample_label]
        result["mask_metrics"][role] = {**versions, "improvement_percent": {
            "mean_xor_union_rate": improvement(old["mean_xor_union_rate"], new["mean_xor_union_rate"]),
            "raw_xor_px": improvement(old["total_xor_px"], new["total_xor_px"]),
            "mean_pair_boundary_p95_px": improvement(old["mean_pair_boundary_p95_px"], new["mean_pair_boundary_p95_px"]),
        }}
    result["colour_strip_separate_diagnostic"] = {
        version: {field: (float(np.mean(values)) if values else None)
                  for field in ("deltaE76_mean", "deltaE76_p95", "absolute_delta_L_mean")
                  for values in [[r["colour_strip"][version][field] for r in rows
                                  if r["colour_strip"][version][field] is not None]]}
        for version in ("v1_source", baseline_label, sample_label)}
    return result


def font(size: int):
    for candidate in ("C:/Windows/Fonts/msyh.ttc", "C:/Windows/Fonts/simhei.ttf"):
        if Path(candidate).is_file():
            return ImageFont.truetype(candidate, size)
    return ImageFont.load_default(size=size)


def composite(rgba: np.ndarray) -> np.ndarray:
    yy, xx = np.indices(rgba.shape[:2])
    checker = np.where(((xx // 14 + yy // 14) % 2)[..., None], 210., 235.)
    a = rgba[..., 3:4].astype(np.float32) / 255
    return np.rint(rgba[..., :3].astype(np.float32) * a + checker * (1 - a)).astype(np.uint8)


def render_worst(row: dict, sample: Path, baseline: Path, source: Path,
                 roi: tuple, canvas: tuple, destination: Path,
                 baseline_label: str, sample_label: str) -> Path:
    cid, n = row["clip_id"], row["to_frame"]
    name, prev_name = f"frame_{n:06d}.png", f"frame_{n-1:06d}.png"
    before = read_crop(source / cid / prev_name, roi, canvas)
    now = read_crop(source / cid / name, roi, canvas)
    flow, valid = flow_pair(gray(before), gray(now))
    rendered = {}
    for version, directory in ((baseline_label, baseline), (sample_label, sample)):
        rgb = read_crop(directory / "人物透明序列" / cid / name, roi, canvas)
        panels = [composite(rgb)]
        for role, mask_dir in MASK_DIRS.items():
            old = read_crop(directory / mask_dir / cid / prev_name, roi, canvas, True) / 255.
            new = read_crop(directory / mask_dir / cid / name, roi, canvas, True) / 255.
            transported = warp(old, flow)
            panel = composite(rgb)
            panel[edge(transported > .5)] = (255, 65, 65)
            panel[edge(new > .5)] = (0, 170, 100)
            panels.append(panel)
        rendered[version] = panels
    w, h = roi[2] - roi[0], roi[3] - roi[1]
    scale = 2
    panel_w, panel_h = w * scale, h * scale
    sheet = Image.new("RGB", (2 * panel_w + 36, 3 * (panel_h + 50) + 90), (250, 248, 252))
    draw = ImageDraw.Draw(sheet)
    draw.text((12, 8), f"{cid} 第 {n-1} → {n} 帧 · 同一 v1 原动作光流", font=font(24), fill=(40, 30, 55))
    draw.text((12, 44), "红：上一帧经光流对齐的边界；绿：当前帧边界。图示保留全部边界，数值仅计可靠光流区。", font=font(18), fill=(80, 60, 90))
    for col, version in enumerate((baseline_label, sample_label)):
        for slot, panel in enumerate(rendered[version]):
            x, y = 12 + col * (panel_w + 12), 82 + slot * (panel_h + 50)
            label = (f"{version} 当前同号 RGB 帧" if slot == 0 else
                     f"{version} {'裙子' if slot == 1 else '上衣保护'}边界 · XOR {row['mask_metrics'][version]['skirt' if slot == 1 else 'jacket']['xor_px']} 像素")
            draw.text((x, y), label, font=font(21), fill=(45, 32, 65))
            sheet.paste(Image.fromarray(panel).resize((panel_w, panel_h), Image.Resampling.NEAREST), (x, y + 40))
    destination.mkdir(parents=True, exist_ok=True)
    path = destination / f"{cid}_{n-1:03d}_{n:03d}_边界对照.jpg"
    sheet.save(path, quality=95, subsampling=0)
    return path


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--library", type=Path, default=Path("丽兹素材库"))
    ap.add_argument("--sample-dir", default="校色样片/v3", help="Version 3 or 4 directory relative to --library")
    args = ap.parse_args()
    cv2.setNumThreads(2)
    library = args.library.resolve()
    sample = under(library, args.sample_dir)
    revision = read_json(sample / "样片索引.json").get("version")
    if revision not in (3, 4):
        raise ValueError("Temporal measurement requires a revision 3 or 4 sample")
    baseline_label, sample_label = f"v{revision-1}", f"v{revision}"
    baseline = library / "校色样片" / baseline_label
    if sample == baseline or sample == library / "校色样片" / "v1":
        raise ValueError("Temporal measurement output must use a separate new sample directory")
    source = library / "校色样片" / "v1" / "人物透明序列"
    errors, snapshots = [], {}
    indices, index_shas = {}, {}
    for version, directory in ((baseline_label, baseline), (sample_label, sample)):
        path = directory / "样片索引.json"
        index_shas[version] = bind(path, None, version + " index", errors, snapshots)
        indices[version] = read_json(path)
        if indices[version].get("version") != int(version[1:]) or tuple(c["id"] for c in indices[version]["clips"]) != IDS:
            raise ValueError(f"Unexpected {version} index or clip order")
        for clip in indices[version]["clips"]:
            if clip["frame_count"] != 121 or [r["frame"] for r in clip["frames"]] != NUMBERS:
                raise ValueError(f"Incomplete {version} index: {clip['id']}")
    config_path = baseline / "裙子蒙版配置.json"
    config_sha = bind(config_path, None, baseline_label + " ROI/keyframe configuration", errors, snapshots)
    config = read_json(config_path)
    report = {
        "version": revision, "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "sample_label": sample_label, "comparison_label": baseline_label,
        "status": "measurement_complete", "sample_index_sha256": index_shas[sample_label],
        "comparison_sample_index_sha256": index_shas[baseline_label], "baseline_roi_config_sha256": config_sha,
        "metric_definition": {
            "flow_source": f"preserved v1 RGB multiplied by unchanged alpha, grayscale, full fixed {baseline_label} skirt ROI",
            "flow": f"DIS medium, finest scale 0, current-to-previous; same flow for {baseline_label} and {sample_label}",
            "confidence": "forward/backward residual < 1.5 canvas pixels; remap inside ROI; current alpha > 32",
            "mask_threshold": "saved skirt L/255 > 0.5; saved coat L0/255; warped previous mask > 0.5",
            "boundary_distance": "current 3x3 morphological boundary to warped previous boundary; OpenCV DIST_L2 mask5; p95 in canvas pixels",
            "means": "arithmetic means over frame pairs; p95 summary is the mean of per-pair p95 values, not pooled p95",
            "keyframe_groups": "shared baseline annotation keyframe numbers; legacy is_keyframe_reset field denotes this group, not a claimed reset in newer masks",
            "improvement": f"100*({baseline_label}-{sample_label})/{baseline_label}; null when baseline is zero; negative values are retained",
            "colour_strip": "Separate shared 6px band around both current versions' skirt/coat boundaries; foreground eroded 6px; source flow confidence; RGB Gaussian sigma3 then Lab deltaE76",
        },
        "limitations": [
            "新版与对照版实际材质区域不同，XOR/union 的分母会改变；必须同时查看原始变化像素、区域面积和边界 P95。",
            "光流补偿排除了多数自然动作，但遮挡、线稿变化和不可靠光流仍会影响结果；它不是人工复核的替代。",
            f"统计区域固定为 {baseline_label} 裙子 ROI；ROI 外的上衣部分不纳入该裙边诊断。",
            "颜色边界带单独报告；恢复褶皱及更宽的阴影层次、材质范围改变可能增加颜色差，不能据此单独判定时序更差。",
            "图中红绿边界包含全部区域；统计仅使用当前 alpha 可见且双向光流可靠的区域。",
        ], "bindings": {}, "clips": [], "rows": [], "worst_boundary_images": [],
    }
    for cid in IDS:
        metas, meta_shas = {}, {}
        for version, directory in (("v1_source", source.parent), (baseline_label, baseline), (sample_label, sample)):
            path = directory / "人物透明序列" / cid / "metadata.json"
            meta_shas[version] = bind(path, None, f"{cid} {version} metadata", errors, snapshots)
            metas[version] = read_json(path)
            if metas[version]["frame_count"] != 121 or [r["frame"] for r in metas[version]["frames"]] != NUMBERS:
                raise ValueError(f"Incomplete metadata: {cid} {version}")
        transform = metas["v1_source"]["transform"]
        if not all(m["transform"] == transform for m in metas.values()):
            raise ValueError(f"Fixed transforms differ: {cid}")
        canvas, roi = tuple(transform["canvas_size"]), fixed_roi(config, transform, cid)
        keyframes = set(map(int, config["clips"][cid]["keyframes"]))
        bindings, clip_rows, previous = [], [], None
        for n in NUMBERS:
            name = f"frame_{n:06d}.png"
            source_path = source / cid / name
            source_sha = bind(source_path, metas["v1_source"]["frames"][n-1].get("sample_rgba_sha256"), f"{cid} #{n} v1 RGB", errors, snapshots)
            rgba = read_crop(source_path, roi, canvas)
            current = {"source": rgba, "gray": gray(rgba), "masks": {}, "rgb": {}}
            binding = {"frame": n, "source_v1_frame_sha256": source_sha, "mask_sha256": {}}
            for version, directory in ((baseline_label, baseline), (sample_label, sample)):
                current["masks"][version], binding["mask_sha256"][version] = {}, {}
                meta_row = metas[version]["frames"][n-1]
                rgb_path = directory / "人物透明序列" / cid / name
                binding[version + "_rgb_sha256"] = bind(rgb_path, meta_row.get("sample_rgba_sha256"), f"{cid} #{n} {version} RGB", errors, snapshots)
                current["rgb"][version] = read_crop(rgb_path, roi, canvas)
                if not np.array_equal(rgba[..., 3], current["rgb"][version][..., 3]):
                    errors.append(f"{cid} #{n} {version}: source alpha differs inside ROI")
                for role, sub in MASK_DIRS.items():
                    path = directory / sub / cid / name
                    field = "skirt_mask_sha256" if role == "skirt" else "jacket_protection_sha256"
                    binding["mask_sha256"][version][role] = bind(path, meta_row.get(field), f"{cid} #{n} {version} {role} mask", errors, snapshots)
                    mask = read_crop(path, roi, canvas, True)
                    if role == "jacket" and np.any((mask != 0) & (mask != 255)):
                        errors.append(f"{cid} #{n} {version}: jacket mask is not binary L0/255")
                    current["masks"][version][role] = mask.astype(np.float32) / 255
            bindings.append(binding)
            if previous is not None:
                flow, valid = flow_pair(previous["gray"], current["gray"])
                visible = rgba[..., 3] > 32
                row = {"clip_id": cid, "from_frame": n-1, "to_frame": n,
                       "is_keyframe_reset": n in keyframes, "roi_xyxy": list(roi),
                       "source_previous_sha256": bindings[-2]["source_v1_frame_sha256"],
                       "source_current_sha256": source_sha,
                       "flow_reliable_fraction": float(valid[visible].mean()) if visible.any() else 0.,
                       "source_mean_motion_px": float(np.linalg.norm(flow, axis=-1)[visible].mean()) if visible.any() else 0.,
                       "mask_metrics": {}, "colour_strip": {}}
                boundaries = np.zeros(rgba.shape[:2], bool)
                for version in (baseline_label, sample_label):
                    row["mask_metrics"][version] = {}
                    for role in MASK_DIRS:
                        metric, _ = mask_metrics(previous["masks"][version][role], current["masks"][version][role], flow, valid, rgba[..., 3])
                        row["mask_metrics"][version][role] = metric
                        boundaries |= edge(current["masks"][version][role] > .5)
                kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (13, 13))
                band = cv2.dilate(boundaries.astype(np.uint8), kernel).astype(bool)
                band &= cv2.erode((rgba[..., 3] > 128).astype(np.uint8), kernel).astype(bool) & valid
                row["colour_strip"]["v1_source"] = colour_metrics(previous["source"], rgba, flow, band)
                for version in (baseline_label, sample_label):
                    row["colour_strip"][version] = colour_metrics(previous["rgb"][version], current["rgb"][version], flow, band)
                clip_rows.append(row)
            previous = current
            if n % 30 == 0 or n == 121:
                print(f"{cid}: {n}/121 frames; {baseline_label}/{sample_label} share source flow and confidence", flush=True)
        report["bindings"][cid] = {"metadata_sha256": meta_shas, "frames": bindings}
        report["clips"].append({"id": cid, "frame_count": 121, "pair_count": len(clip_rows),
                                "roi_xyxy": list(roi), "keyframes": sorted(keyframes),
                                "overall": summarize(clip_rows, baseline_label, sample_label),
                                "keyframe_pairs": summarize([r for r in clip_rows if r["is_keyframe_reset"]], baseline_label, sample_label),
                                "ordinary_pairs": summarize([r for r in clip_rows if not r["is_keyframe_reset"]], baseline_label, sample_label)})
        report["rows"].extend(clip_rows)
    rows = report["rows"]
    if len(rows) != 360:
        raise ValueError(f"Expected 360 frame pairs, got {len(rows)}")
    report["overall"] = summarize(rows, baseline_label, sample_label)
    report["keyframe_pairs"] = summarize([r for r in rows if r["is_keyframe_reset"]], baseline_label, sample_label)
    report["ordinary_pairs"] = summarize([r for r in rows if not r["is_keyframe_reset"]], baseline_label, sample_label)
    report["worst_image_selection"] = f"Six largest max({baseline_label},{sample_label}) skirt XOR/union rates across all 360 pairs; unchanged metric confidence rules"
    worst = sorted(rows, key=lambda r: max(r["mask_metrics"][v]["skirt"]["xor_union_rate"] for v in (baseline_label, sample_label)), reverse=True)[:6]
    for row in worst:
        clip = next(c for c in report["clips"] if c["id"] == row["clip_id"])
        meta = read_json(source / row["clip_id"] / "metadata.json")
        path = render_worst(row, sample, baseline, source, tuple(clip["roi_xyxy"]), tuple(meta["transform"]["canvas_size"]), sample / "审阅" / "时序对照", baseline_label, sample_label)
        report["worst_boundary_images"].append({"clip_id": row["clip_id"], "from_frame": row["from_frame"], "to_frame": row["to_frame"],
                                                "path": path.relative_to(sample).as_posix(), "sha256": sha256(path)})
    for path, signature in snapshots.items():
        stat = Path(path).stat()
        if (stat.st_size, stat.st_mtime_ns) != signature:
            errors.append(f"Input changed during measurement: {path}")
    report["binding_validation"] = {"status": "pass" if not errors else "failed", "errors": errors,
                                    "mask_png_count": 2 * 363 * 2, "source_v1_png_count": 363,
                                    "input_file_count": len(snapshots)}
    report["status"] = "measurement_complete" if not errors else "measurement_complete_binding_failed"
    report["frame_pair_count"] = 360
    report["completed_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    destination = sample / "审阅" / "时序稳定性.json"
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    print(destination, flush=True)
    print(f"360 pairs; 1452 mask PNGs bound; binding validation {'failed' if errors else 'pass'}", flush=True)
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
