#!/usr/bin/env python3
"""Build large v1/sample waist-cuff and knee-hem boundary review sheets.

Outputs stay in .cache by default; --delivery-review permits the exact v4
审阅/边界全帧 evidence directory. Each page contains twelve same-frame
pairs in two columns and six rows; each version has a 420px review viewport.
Separate contour sheets preserve the RGB cloth and draw mask outlines only.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageOps

IDS = ("LZ001", "LZ009", "LZ014")
VIEW_WIDTH = 420
GAP = 12


def read(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8-sig"))


def sha(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def font(size: int):
    for candidate in ("C:/Windows/Fonts/msyh.ttc", "C:/Windows/Fonts/simhei.ttf"):
        if Path(candidate).is_file():
            return ImageFont.truetype(candidate, size)
    return ImageFont.load_default(size=size)


def under(root: Path, relative: str) -> Path:
    p = Path(relative)
    if p.is_absolute() or ".." in p.parts:
        raise ValueError(f"Expected a path relative to its root: {relative}")
    result = (root / p).resolve()
    if not result.is_relative_to(root.resolve()):
        raise ValueError(f"Path outside its root: {relative}")
    return result


def fixed_boxes(meta: dict, cfg: dict | None, cid: str) -> tuple[dict, dict]:
    rois = [r.get("mask_diagnostics", {}).get("roi_xyxy") for r in meta["frames"]]
    if any(not r or len(r) != 4 for r in rois):
        raise ValueError(f"{cid}: every frame must declare mask_diagnostics.roi_xyxy")
    base = np.asarray(rois, np.int32)
    x0, y0 = base[:, :2].min(axis=0)
    x1, y1 = base[:, 2:].max(axis=0)
    original = [int(x0), int(y0), int(x1), int(y1)]
    # Raised sleeves can leave the skirt ROI. A fixed union of all annotated
    # cuffs keeps both sleeves visible in every frame without following/zooming.
    cuff_points = []
    if cfg and cid in cfg.get("clips", {}):
        t = meta["transform"]
        for key in cfg["clips"][cid]["keyframes"].values():
            for polygon in key.get("cuffs", []):
                cuff_points.extend((np.asarray(polygon, np.float32) * float(t["scale"]) +
                                    np.asarray(t["translation"], np.float32)).tolist())
    if cuff_points:
        points = np.asarray(cuff_points)
        x0 = min(x0, int(np.floor(points[:, 0].min())) - 12)
        y0 = min(y0, int(np.floor(points[:, 1].min())) - 12)
        x1 = max(x1, int(np.ceil(points[:, 0].max())) + 13)
    w, h = meta["transform"]["canvas_size"]
    x0, y0, x1, y1 = max(0, int(x0)), max(0, int(y0)), min(w, int(x1)), min(h, int(y1))
    if x1 <= x0 or y1 <= y0:
        raise ValueError(f"{cid}: invalid fixed ROI")
    height = y1 - y0
    boxes = {"upper": (x0, y0, x1, int(round(y0 + .45 * height))),
             "lower": (x0, int(round(y0 + .35 * height)), x1, y1)}
    return boxes, {"metadata_roi_xyxy": original, "fixed_full_roi_xyxy": [x0, y0, x1, y1],
                   "cuff_union_extension": bool(cuff_points),
                   "upper_fraction": [0, .45], "lower_fraction": [.35, 1],
                   "coordinate_space": "unchanged full delivered canvas pixels"}


def checker(w: int, h: int) -> Image.Image:
    yy, xx = np.indices((h, w))
    a = np.where(((xx // 14 + yy // 14) % 2)[..., None], 212, 235)
    return Image.fromarray(np.repeat(a, 3, axis=-1).astype(np.uint8))


def viewport(rgba: Image.Image, box: tuple, height: int,
             masks: dict[str, np.ndarray] | None = None) -> Image.Image:
    crop = rgba.crop(box)
    thumb = ImageOps.contain(crop, (VIEW_WIDTH, height), Image.Resampling.LANCZOS)
    result = checker(VIEW_WIDTH, height)
    pos = ((VIEW_WIDTH - thumb.width) // 2, (height - thumb.height) // 2)
    result.paste(thumb, pos, thumb.getchannel("A"))
    if masks:
        draw = ImageDraw.Draw(result)
        sx, sy = thumb.width / crop.width, thumb.height / crop.height
        colours = {"skirt": (0, 165, 140), "jacket": (235, 75, 35)}
        # Polylines only: no filled polygons or alpha replacement hides cloth.
        for role, full in masks.items():
            local = (full[box[1]:box[3], box[0]:box[2]] > 127).astype(np.uint8)
            contours, _ = cv2.findContours(local, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)
            for contour in contours:
                pts = [(pos[0] + float(p[0][0]) * sx, pos[1] + float(p[0][1]) * sy)
                       for p in contour]
                if len(pts) > 1:
                    draw.line(pts + [pts[0]], fill=colours[role], width=1)
    return result


def sheet(region: str, cid: str, revision: int, page: int, height: int,
          contours: bool) -> tuple[Image.Image, ImageDraw.ImageDraw]:
    pair_width = VIEW_WIDTH * 2 + GAP
    row_height = height + 45
    image = Image.new("RGB", (pair_width * 2 + 54, row_height * 6 + 85), (250, 248, 252))
    draw = ImageDraw.Draw(image)
    title = "上部 · 腰尖、衣摆与双袖口" if region == "upper" else "下部 · 膝、后裙与靴上缘"
    draw.text((14, 10), f"{cid} {title} · 第 {page}/11 页 · 左 v1 / 右 v{revision}",
              font=font(23), fill=(45, 32, 65))
    text = ("轮廓：青绿为裙子资格区，橙红为上衣保护区；两版叠加同一当前样片蒙版，仅画线。"
            if contours else "每个版本 420 像素宽；全部帧共用固定裁切，保留原 RGB、透明度与动作。")
    draw.text((14, 46), text, font=font(17), fill=(90, 70, 105))
    return image, draw


def process(library: Path, sample: Path, output: Path, clip: dict,
            cfg: dict | None, index_sha: str) -> dict:
    cid = clip["id"]
    new_dir = under(sample, clip["rgba_directory"])
    old_dir = library / "校色样片" / "v1" / "人物透明序列" / cid
    meta_path, old_meta_path = new_dir / "metadata.json", old_dir / "metadata.json"
    meta, old_meta = read(meta_path), read(old_meta_path)
    revision = int(meta["version"])
    if clip["frame_count"] != 121 or [f["frame"] for f in clip["frames"]] != list(range(1, 122)):
        raise ValueError(f"{cid}: incomplete ordered 121-frame sample")
    if meta["transform"] != old_meta["transform"]:
        raise ValueError(f"{cid}: fixed transform differs from v1")
    boxes, roi_record = fixed_boxes(meta, cfg, cid)
    heights = {region: max(120, int(round((box[3] - box[1]) / (box[2] - box[0]) * VIEW_WIDTH)))
               for region, box in boxes.items()}
    report = {"version": 1, "sample_revision": revision, "clip_id": cid, "frame_count": 121,
              "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
              "pair_order": f"left v1, right v{revision}", "sample_index_sha256": index_sha,
              "source_v1_metadata_sha256": sha(old_meta_path), "sample_metadata_sha256": sha(meta_path),
              "layout": {"columns": 2, "rows": 6, "pairs_per_page": 12,
                         "per_version_viewport_width_px": VIEW_WIDTH},
              "roi": roi_record, "regions": {r: {"bbox": list(b), "pages": [], "contour_pages": []}
                                              for r, b in boxes.items()}, "frames": []}
    clip_out = output / cid
    snapshots = {}
    for page in range(1, 12):
        boards = {(r, lines): sheet(r, cid, revision, page, heights[r], lines)
                  for r in boxes for lines in (False, True)}
        start, end = (page-1)*12 + 1, min(121, page*12)
        for slot, n in enumerate(range(start, end+1)):
            name = f"frame_{n:06d}.png"
            old_path, new_path = old_dir / name, new_dir / name
            paths = {"v1_rgb": old_path, "sample_rgb": new_path,
                     "skirt_mask": sample / "裙子蒙版" / cid / name,
                     "jacket_mask": sample / "上衣保护蒙版" / cid / name}
            hashes = {}
            for label, path in paths.items():
                stat = path.stat()
                snapshots[str(path)] = (stat.st_size, stat.st_mtime_ns)
                hashes[label + "_sha256"] = sha(path)
            with Image.open(old_path) as a, Image.open(new_path) as b:
                if a.mode != "RGBA" or b.mode != "RGBA" or a.size != b.size:
                    raise ValueError(f"{cid} #{n}: expected matching RGBA canvases")
                old, new = a.copy(), b.copy()
            if old.getchannel("A").tobytes() != new.getchannel("A").tobytes():
                raise ValueError(f"{cid} #{n}: alpha differs from v1")
            masks = {}
            for role, label in (("skirt", "skirt_mask"), ("jacket", "jacket_mask")):
                with Image.open(paths[label]) as mask:
                    if mask.mode != "L" or mask.size != new.size:
                        raise ValueError(f"{cid} #{n}: expected full-canvas L mask")
                    masks[role] = np.asarray(mask).copy()
            record = {"frame": n, "time_sec": float(clip["frames"][n-1]["time_sec"]),
                      "page": page, "alpha_pixel_identical": True, **hashes}
            report["frames"].append(record)
            for region, box in boxes.items():
                for contours in (False, True):
                    image, draw = boards[(region, contours)]
                    row_height = heights[region] + 45
                    x = 14 + (slot % 2) * (VIEW_WIDTH*2 + GAP + 26)
                    y = 82 + (slot // 2) * row_height
                    draw.text((x, y), f"#{n:06d} · {record['time_sec']:.3f}s · v1 / v{revision}",
                              font=font(19), fill=(45, 32, 65))
                    for i, rgba in enumerate((old, new)):
                        panel = viewport(rgba, box, heights[region], masks if contours else None)
                        image.paste(panel, (x + i*(VIEW_WIDTH+GAP), y+32))
        for (region, contours), (image, _) in boards.items():
            folder = region + ("_contours" if contours else "")
            dest = clip_out / folder / f"page_{page:03d}.jpg"
            dest.parent.mkdir(parents=True, exist_ok=True)
            image.save(dest, quality=96, subsampling=0)
            report["regions"][region]["contour_pages" if contours else "pages"].append(
                {"page": page, "start_frame": start, "end_frame": end, "frame_count": end-start+1,
                 "path": dest.relative_to(output).as_posix(), "sha256": sha(dest), "size": list(image.size)})
        print(f"{cid}: {start}–{end} / 121; upper/lower clean and contour sheets", flush=True)
    for path, signature in snapshots.items():
        stat = Path(path).stat()
        if (stat.st_size, stat.st_mtime_ns) != signature:
            raise ValueError(f"Input changed during boundary review: {path}")
    destination = clip_out / "manifest.json"
    destination.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return {"id": cid, "manifest": destination.relative_to(output).as_posix(),
            "manifest_sha256": sha(destination), "frame_count": 121, "review_page_count": 44}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--library", type=Path, default=Path("丽兹素材库"))
    ap.add_argument("--sample-dir", default="校色样片/v3", help="Sample directory relative to --library")
    ap.add_argument("--ids", nargs="+", default=list(IDS), choices=IDS)
    ap.add_argument("--out", type=Path, help="Output directory; default: sample/.cache/v4_diagnosis")
    ap.add_argument("--delivery-review", action="store_true",
                    help="Allow revision 4 evidence only at explicit --out sample/审阅/边界全帧")
    args = ap.parse_args()
    if len(set(args.ids)) != len(args.ids):
        raise ValueError("Duplicate requested clip IDs")
    library = args.library.resolve()
    sample = under(library, args.sample_dir)
    index_path = sample / "样片索引.json"
    index, index_sha = read(index_path), sha(index_path)
    output = (args.out.resolve() if args.out else sample / ".cache" / "v4_diagnosis")
    delivery_path = (sample / "审阅" / "边界全帧").resolve()
    if args.delivery_review:
        if index.get("version") != 4 or args.out is None or output != delivery_path:
            raise ValueError("--delivery-review requires version 4 and explicit --out exactly sample/审阅/边界全帧")
    elif not output.is_relative_to(library) or ".cache" not in output.relative_to(library).parts:
        raise ValueError("Boundary review output must stay in .cache; final v4 evidence requires --delivery-review")
    config_path = sample / "裙子蒙版配置.json"
    cfg = read(config_path) if config_path.is_file() else None
    clips = {c["id"]: c for c in index["clips"]}
    output.mkdir(parents=True, exist_ok=True)
    records = [process(library, sample, output, clips[cid], cfg, index_sha) for cid in args.ids]
    # Per-run names and per-clip folders permit concurrent, disjoint clip runs.
    run = {"version": 1, "sample_revision": index["version"], "sample_index_sha256": index_sha,
           "mask_config_sha256": sha(config_path) if cfg else None,
           "generator_sha256": sha(Path(__file__)), "clips": records}
    path = output / ("manifest_" + "_".join(args.ids) + ".json")
    path.write_text(json.dumps(run, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(path, flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
