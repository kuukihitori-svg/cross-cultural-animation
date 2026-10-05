#!/usr/bin/env python3
"""Preserve source clips and prepare an auditable, every-frame review archive.

No inference about actions or naming is performed. Decoding retains every decoded
video frame as RGB PNG; review JPEGs are navigation aids, not replacement masters.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import re
import shutil
import stat
import sys
from datetime import datetime, timezone
from pathlib import Path

import av
from PIL import Image, ImageDraw, ImageFont, ImageOps


VIDEO_SUFFIXES = {".mp4", ".mov", ".mkv", ".webm", ".avi", ".m4v"}
SCHEMA_VERSION = 1


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def audio_metadata(container) -> dict:
    streams = []
    for stream in container.streams.audio:
        context = stream.codec_context
        layout = getattr(context, "layout", None)
        streams.append({
            "index": stream.index,
            "codec": context.name,
            "sample_rate": context.sample_rate,
            "channels": getattr(context, "channels", None),
            "layout": layout.name if layout else None,
            "duration_sec": float(stream.duration * stream.time_base) if stream.duration is not None else None,
        })
    return {"audio_stream_count": len(streams), "audio_streams": streams,
            "has_audio_track": bool(streams),
            "sound_status": "audio_track_present_not_amplitude_checked" if streams else "no_audio_track"}


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        while chunk := stream.read(1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


def source_key(path: Path):
    animation = re.match(r"^动画\s*(\d+)", path.stem)
    if animation:
        return (0, int(animation.group(1)), path.name.casefold())
    return (1, 0, path.name.casefold())


def relative(path: Path, root: Path) -> str:
    return path.relative_to(root).as_posix()


def save_json(path: Path, value: dict):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + ".tmp")
    temp.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(temp, path)


def load_font(size: int):
    candidates = [
        Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts/msyh.ttc",
        Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts/msjh.ttc",
        Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts/arial.ttf",
        Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
    ]
    for font in candidates:
        if font.is_file():
            try:
                return ImageFont.truetype(str(font), size)
            except OSError:
                continue
    return ImageFont.load_default(size=size)


def frame_time(value) -> str:
    return "unknown" if value is None else f"{value:.3f}s"


def contact_sheet(clip: dict, frames: list[dict], root: Path, dest: Path,
                  title: str, columns: int = 5, rows: int = 6,
                  cell_width: int = 220, cell_height: int = 160,
                  group_labels: list[str] | None = None):
    margin, gutter, header, caption = 16, 6, 72, 28
    width = margin * 2 + columns * cell_width + (columns - 1) * gutter
    height = header + margin + rows * cell_height + (rows - 1) * gutter
    canvas = Image.new("RGB", (width, height), "#e9edf3")
    draw = ImageDraw.Draw(canvas)
    draw.text((margin, 10), title, font=load_font(22), fill="#18212f")
    subtitle = f"{clip['id']} | {clip['width']} x {clip['height']} | {clip['frame_count']} frames | {clip.get('fps', 0):.3f} fps"
    draw.text((margin, 42), subtitle, font=load_font(16), fill="#42516a")
    font = load_font(15)
    for index, record in enumerate(frames):
        x = margin + (index % columns) * (cell_width + gutter)
        y = header + (index // columns) * (cell_height + gutter)
        draw.rectangle((x, y, x + cell_width - 1, y + cell_height - 1), fill="white")
        with Image.open(root / record["path"]) as image:
            thumb = ImageOps.contain(image.convert("RGB"), (cell_width, cell_height - caption), Image.Resampling.LANCZOS)
            canvas.paste(thumb, (x + (cell_width - thumb.width) // 2,
                                 y + (cell_height - caption - thumb.height) // 2))
        prefix = (group_labels[index] + " ") if group_labels else ""
        label = f"{prefix}#{record['frame']:06d}  {frame_time(record['time_sec'])}"
        draw.text((x + 5, y + cell_height - caption + 4), label, font=font, fill="#101820")
    dest.parent.mkdir(parents=True, exist_ok=True)
    temp = dest.with_name(dest.stem + ".tmp.jpg")
    canvas.save(temp, quality=94, subsampling=0)
    os.replace(temp, dest)


def completed_outputs_exist(clip: dict, root: Path) -> bool:
    count = clip.get("frame_count", 0)
    if clip.get("status") != "complete" or count <= 0:
        return False
    records = clip.get("frames", [])
    if len(records) != count or not all((root / rec["path"]).is_file() for rec in records):
        return False
    review = clip.get("review", {})
    paths = [clip.get("original_path", ""), review.get("overview", ""), review.get("endpoints", "")]
    paths += review.get("all_frame_pages", [])
    return bool(paths) and all(p and (root / p).is_file() for p in paths)


def copy_original(source: Path, root: Path, clip: dict):
    dest = root / clip["original_path"]
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists():
        if sha256_file(dest) != clip["sha256"]:
            raise RuntimeError(f"Existing master differs from source: {dest}. Use a new output directory.")
        return
    temporary = dest.with_name(dest.name + ".copying")
    shutil.copy2(source, temporary)
    if sha256_file(temporary) != clip["sha256"]:
        raise RuntimeError(f"Source changed during copy: {source}")
    os.replace(temporary, dest)
    # The preserved copy is deliberately read-only; source permissions are untouched.
    dest.chmod(stat.S_IREAD | stat.S_IRGRP | stat.S_IROTH)


def decode_clip(source: Path, root: Path, clip: dict):
    frame_dir = root / ".cache" / "frames" / clip["id"]
    frame_dir.mkdir(parents=True, exist_ok=True)
    records = []
    with av.open(str(source), mode="r") as container:
        videos = container.streams.video
        if not videos:
            raise RuntimeError(f"No video stream: {source}")
        stream = videos[0]
        stream.thread_type = "AUTO"
        average_rate = stream.average_rate
        fps = float(average_rate) if average_rate else 0.0
        clip.update({
            "video_stream_index": stream.index,
            "codec": stream.codec_context.name,
            "pixel_format": stream.codec_context.format.name if stream.codec_context.format else None,
            "declared_frame_count": stream.frames,
            "fps": fps,
            "fps_fraction": str(average_rate) if average_rate else None,
            "stream_time_base": str(stream.time_base),
            "stream_start_time": stream.start_time,
            "stream_duration_sec": float(stream.duration * stream.time_base) if stream.duration is not None else None,
            "container_duration_sec": container.duration / av.time_base if container.duration is not None else None,
            "stream_metadata": dict(stream.metadata),
            "frames": [],
        })
        clip.update(audio_metadata(container))
        first_pts_seconds = None
        for frame_number, frame in enumerate(container.decode(stream), start=1):
            time_base = frame.time_base or stream.time_base
            pts_seconds = float(frame.pts * time_base) if frame.pts is not None and time_base else None
            if first_pts_seconds is None and pts_seconds is not None:
                first_pts_seconds = pts_seconds
            time_sec = pts_seconds - first_pts_seconds if pts_seconds is not None else None
            dest = frame_dir / f"frame_{frame_number:06d}.png"
            if not dest.exists():
                temp = dest.with_name(dest.stem + ".tmp.png")
                frame.to_image().save(temp, compress_level=3)
                os.replace(temp, dest)
            frame_duration = getattr(frame, "duration", None)
            records.append({
                "frame": frame_number,
                "pts": frame.pts,
                "time_base": str(time_base) if time_base else None,
                "pts_seconds": pts_seconds,
                "time_sec": time_sec,
                "duration_sec": float(frame_duration * time_base) if frame_duration and time_base else None,
                "width": frame.width,
                "height": frame.height,
                "path": relative(dest, root),
            })
            if frame_number == 1:
                clip.update({"width": frame.width, "height": frame.height})
            if frame_number % 120 == 0:
                print(f"  {clip['id']}: decoded {frame_number} frames", flush=True)
    if not records:
        raise RuntimeError(f"No frames decoded: {source}")
    clip["frame_count"] = len(records)
    clip["frames"] = records
    clip["first_pts_seconds"] = first_pts_seconds
    last = records[-1]
    last_duration = last["duration_sec"] or (1.0 / fps if fps else 0)
    clip["decoded_duration_sec"] = last["time_sec"] + last_duration if last["time_sec"] is not None else None
    clip["duration_sec"] = clip["stream_duration_sec"] or clip["container_duration_sec"] or clip["decoded_duration_sec"]
    clip["variable_frame_dimensions"] = len({(rec["width"], rec["height"]) for rec in records}) > 1
    clip["timestamp_monotonic"] = all(a["time_sec"] is not None and b["time_sec"] is not None and b["time_sec"] >= a["time_sec"]
                                     for a, b in zip(records, records[1:]))


def make_review(clip: dict, root: Path):
    records = clip["frames"]
    pages = []
    page_count = math.ceil(len(records) / 30)
    for offset in range(0, len(records), 30):
        page_number = offset // 30 + 1
        dest = root / "审阅" / "全帧" / clip["id"] / f"page_{page_number:03d}.jpg"
        contact_sheet(clip, records[offset:offset + 30], root, dest,
                      f"{clip['id']} ALL FRAMES | Page {page_number}/{page_count}")
        pages.append(relative(dest, root))
    # Sixteen uniform samples are explicitly navigation aids; the all-frame pages include every frame.
    indices = [round(i * (len(records) - 1) / 15) for i in range(16)]
    overview = root / "审阅" / "overview" / f"{clip['id']}.jpg"
    contact_sheet(clip, [records[i] for i in indices], root, overview,
                  f"{clip['id']} OVERVIEW | 16 evenly spaced frames", 4, 4, 260, 190)
    start_records, end_records = records[:8], records[-8:]
    endpoints = root / "审阅" / "endpoints" / f"{clip['id']}.jpg"
    contact_sheet(clip, start_records + end_records, root, endpoints,
                  f"{clip['id']} ENDPOINTS | first 8 / last 8 frames", 4, 4, 260, 190,
                  ["START"] * len(start_records) + ["END"] * len(end_records))
    clip["review"] = {"all_frame_pages": pages, "overview": relative(overview, root),
                      "endpoints": relative(endpoints, root), "all_frame_page_size": 30}


def parse_ids(values: list[str] | None) -> set[str] | None:
    if not values:
        return None
    result = set()
    for value in values:
        for item in value.split(","):
            item = item.strip().upper()
            match = re.fullmatch(r"LZ(\d+)-LZ(\d+)", item)
            if match:
                result.update(f"LZ{index:03d}" for index in range(int(match[1]), int(match[2]) + 1))
            elif re.fullmatch(r"LZ\d+", item):
                result.add(f"LZ{int(item[2:]):03d}")
            elif item:
                raise ValueError(f"Invalid ID: {item}. Example: LZ001,LZ002 or LZ001-LZ010")
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True, help="Read-only source folder; direct child videos are catalogued")
    parser.add_argument("--out", type=Path, required=True, help="Writable archive directory")
    parser.add_argument("--ids", nargs="+", help="Subset, e.g. LZ001 LZ002 or LZ001-LZ010; IDs always derive from the entire inventory")
    parser.add_argument("--review-only", action="store_true", help="Rebuild sheets from existing decoded frames")
    args = parser.parse_args()
    source, root = args.source.resolve(), args.out.resolve()
    if not source.is_dir():
        parser.error(f"Source folder does not exist: {source}")
    if root == source or root.is_relative_to(source):
        parser.error("Output must not be the source folder or a child of it")
    selected = parse_ids(args.ids)
    files = sorted((path for path in source.iterdir() if path.is_file() and path.suffix.lower() in VIDEO_SUFFIXES), key=source_key)
    if not files:
        parser.error("No supported videos in the direct source folder")
    root.mkdir(parents=True, exist_ok=True)
    manifest_path = root / "索引" / "manifest.json"
    previous = json.loads(manifest_path.read_text(encoding="utf-8")) if manifest_path.exists() else {}
    old_by_id = {clip["id"]: clip for clip in previous.get("clips", [])}
    clips, hash_first = [], {}
    for index, path in enumerate(files, start=1):
        clip_id = f"LZ{index:03d}"
        digest = sha256_file(path)
        old = old_by_id.get(clip_id)
        if old and (old.get("source_name") != path.name or old.get("sha256") != digest):
            raise RuntimeError(f"Source mapping changed for {clip_id}; use a new output directory to preserve stable IDs.")
        clip = dict(old) if old else {"id": clip_id, "status": "pending"}
        clip.update({"source_name": path.name, "source_path": str(path), "source_bytes": path.stat().st_size,
                     "sha256": digest, "original_path": f"原始视频/{clip_id}{path.suffix.lower()}",
                     "duplicate_of": hash_first.get(digest), "frame_directory": f".cache/frames/{clip_id}"})
        # Inventory probing also enriches resumed, already complete clips without rewriting frames.
        with av.open(str(path), mode="r") as probe:
            clip.update(audio_metadata(probe))
            if probe.streams.video:
                video = probe.streams.video[0]
                nominal = video.base_rate or video.guessed_rate
                clip["nominal_fps"] = float(nominal) if nominal else None
                clip["nominal_fps_fraction"] = str(nominal) if nominal else None
        hash_first.setdefault(digest, clip_id)
        clips.append(clip)
    unknown = selected - {clip["id"] for clip in clips} if selected else set()
    if unknown:
        parser.error(f"Unknown IDs: {', '.join(sorted(unknown))}")
    manifest = {"schema_version": SCHEMA_VERSION, "created_at": previous.get("created_at", utc_now()),
                "updated_at": utc_now(), "source_directory": str(source), "output_directory": str(root),
                "id_order": "动画 numbered clips first, then other filenames lexically",
                "frame_number_base": 1, "time_reference": "seconds relative to first decoded frame PTS",
                "source_video_count": len(clips), "clips": clips,
                "completed_clip_count": sum(c.get("status") == "complete" for c in clips),
                "decoded_frame_count": sum(c.get("frame_count", 0) for c in clips)}
    save_json(manifest_path, manifest)
    failures = []
    for clip, path in zip(clips, files):
        if selected and clip["id"] not in selected:
            continue
        if not args.review_only and completed_outputs_exist(clip, root):
            print(f"SKIP {clip['id']} {clip['source_name']} (complete)", flush=True)
            continue
        try:
            print(f"PROCESS {clip['id']} {clip['source_name']}", flush=True)
            clip["status"] = "processing"
            clip.pop("error", None)
            save_json(manifest_path, manifest)
            copy_original(path, root, clip)
            if not args.review_only:
                decode_clip(path, root, clip)
            elif not clip.get("frames"):
                raise RuntimeError("--review-only requires decoded frame metadata")
            make_review(clip, root)
            clip["status"] = "complete"
            clip["completed_at"] = utc_now()
            print(f"DONE {clip['id']}: {clip['frame_count']} frames, {len(clip['review']['all_frame_pages'])} pages", flush=True)
        except Exception as exc:
            clip["status"] = "error"
            clip["error"] = f"{type(exc).__name__}: {exc}"
            failures.append(clip["id"])
            print(f"ERROR {clip['id']}: {clip['error']}", file=sys.stderr, flush=True)
        finally:
            manifest["updated_at"] = utc_now()
            manifest["completed_clip_count"] = sum(c.get("status") == "complete" for c in clips)
            manifest["decoded_frame_count"] = sum(c.get("frame_count", 0) for c in clips)
            save_json(manifest_path, manifest)
    print(f"MANIFEST {manifest_path}", flush=True)
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
