#!/usr/bin/env python3
"""Merge verified clip notes and matte metadata into a portable offline library.

Default mode checks all 44 clips, every reviewed source frame/page, every
transparent PNG, and full-frame manual QA tied to the current transparent export.
--partial is an explicitly labelled preview of unfinished work.
The renderer never changes source videos, the source manifest, or matte metadata.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
from datetime import datetime, timezone
from pathlib import Path


NOTE_FILES = ("notes_LZ001_LZ014.json", "notes_LZ015_LZ029.json", "notes_LZ030_LZ044.json")
TRANSPARENT_REVIEW_GLOB = "transparent_review_*.json"
MIN_EXPORT_VERSION = 4
EXPECTED_IDS = {f"LZ{i:03d}" for i in range(1, 45)}


def read_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def safe_relative(value: str, root: Path) -> str:
    path = Path(value)
    if path.is_absolute():
        path = path.resolve().relative_to(root)
    resolved = (root / path).resolve()
    if not resolved.is_relative_to(root):
        raise ValueError(f"Path is outside the library: {value}")
    return resolved.relative_to(root).as_posix()


def existing_relative(value: str | None, root: Path) -> str | None:
    if not value:
        return None
    result = safe_relative(value, root)
    return result if (root / result).is_file() else None


def write_json(path: Path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(temporary, path)


def digest_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def named_copy(clip: dict, note: dict | None, root: Path) -> str | None:
    if not note:
        return None
    source = root / safe_relative(clip["original_path"], root)
    if not source.is_file():
        return None
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", note["short_name"]).strip(" .")
    if not name:
        raise ValueError(f"Empty safe filename for {clip['id']}")
    dest = root / "命名视频" / f"{clip['id']}_{name}{source.suffix}"
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists():
        if digest_file(dest) != clip["sha256"]:
            raise ValueError(f"Named clip has unexpected contents: {dest}")
    else:
        try:
            # A hard link avoids duplicating video storage. Neither linked copy is edited.
            os.link(source, dest)
        except OSError:
            shutil.copy2(source, dest)
        if digest_file(dest) != clip["sha256"]:
            raise ValueError(f"Named clip SHA mismatch: {dest}")
    return dest.relative_to(root).as_posix()


def normalize_transitions(raw, root: Path) -> list[dict]:
    if isinstance(raw, list):
        edges = raw
    elif isinstance(raw, dict):
        edges = raw.get("transitions", raw.get("edges", raw.get("connections", [])))
    else:
        raise ValueError("transitions.json must be an array or an object containing transitions/edges")
    result = []
    for edge in edges:
        source = edge.get("source", edge.get("from_id", edge.get("from")))
        target = edge.get("target", edge.get("to_id", edge.get("to")))
        if source not in EXPECTED_IDS or target not in EXPECTED_IDS:
            raise ValueError(f"Unknown transition endpoint: {source} -> {target}")
        normalized = dict(edge)
        normalized["source"] = source
        normalized["target"] = target
        normalized["source_frame"] = edge.get("source_frame", edge.get("from_frame"))
        normalized["target_frame"] = edge.get("target_frame", edge.get("to_frame"))
        positive = edge.get("verified") is True or edge.get("verified_by") == "visual_endpoint_review" or edge.get("status") in {"verified", "已核验"}
        normalized["verified"] = positive if edge.get("verified") is not False else False
        normalized["rating"] = edge.get("rating", edge.get("status", "未分级"))
        normalized["reason"] = edge.get("reason", "")
        for field in ("comparison_image", "preview_path", "comparison_path"):
            if normalized.get(field):
                normalized[field] = existing_relative(normalized[field], root)
        if normalized.get("normalized_alignment"):
            normalized["normalized_alignment"] = dict(normalized["normalized_alignment"])
            alignment = normalized["normalized_alignment"]
            alignment["comparison_path"] = existing_relative(alignment.get("comparison_path"), root)
        result.append(normalized)
    return result


def validate_note(note: dict, clip: dict, root: Path):
    clip_id = clip["id"]
    required = {"id", "short_name", "summary", "start_pose", "end_pose", "facing_start", "facing_end",
                "action_segments", "reusable_tags", "reusable_rating", "loop_rating", "loop_reason",
                "quality_notes", "reviewed_pages", "reviewed_frame_count"}
    missing = required - note.keys()
    if missing:
        raise ValueError(f"{clip_id} note lacks: {sorted(missing)}")
    if not 2 <= len(note["short_name"]) <= 8:
        raise ValueError(f"{clip_id} short_name must contain 2-8 characters")
    if note["reviewed_frame_count"] != clip["frame_count"]:
        raise ValueError(f"{clip_id} reviewed_frame_count differs from source frame_count")
    expected_pages = set(clip["review"]["all_frame_pages"])
    if not expected_pages.issubset(set(note["reviewed_pages"])):
        raise ValueError(f"{clip_id} notes do not cover every all-frame review page")
    if any(not (root / safe_relative(page, root)).is_file() for page in expected_pages):
        raise ValueError(f"{clip_id} all-frame page is missing")
    if note["reusable_rating"] not in {"推荐", "有限", "不推荐"}:
        raise ValueError(f"{clip_id} invalid reusable_rating")
    if note["loop_rating"] not in {"可直接循环", "需过渡", "不适合"}:
        raise ValueError(f"{clip_id} invalid loop_rating")
    for segment in note["action_segments"]:
        if not 1 <= segment["start_frame"] <= segment["end_frame"] <= clip["frame_count"]:
            raise ValueError(f"{clip_id} invalid action interval: {segment}")
        if not isinstance(segment["reuse_suitable"], bool):
            raise ValueError(f"{clip_id} reuse_suitable must be a boolean")


def transparent_review(record: dict | None, clip: dict, matte: dict | None, root: Path, partial: bool) -> dict:
    """A QA record is valid only for the exact final export that was viewed."""
    clip_id = clip["id"]
    if not record:
        if not partial:
            raise ValueError(f"{clip_id} missing full-frame transparent manual QA")
        return {"current": False, "status": "待复核", "validation_issues": ["尚无透明全帧人工复核记录"]}
    required = {"id", "reviewed_frame_count", "reviewed_pages", "reference_frame", "export_completed_at",
                "status", "issues", "summary"}
    if required - record.keys():
        raise ValueError(f"{clip_id} transparent manual QA lacks {sorted(required-record.keys())}")
    if record["status"] not in {"通过", "有限可用", "需修正"}:
        raise ValueError(f"{clip_id} invalid transparent manual QA status: {record['status']}")
    if not isinstance(record["issues"], list) or not isinstance(record["reviewed_pages"], list):
        raise ValueError(f"{clip_id} transparent QA issues/pages must be arrays")
    errors = []
    transform = (matte or {}).get("transform", {})
    if not matte or matte.get("status") != "complete":
        errors.append("人物透明序列尚未完成")
    if (matte or {}).get("version", 0) < MIN_EXPORT_VERSION:
        errors.append("尚未导出最终尺寸版本")
    if record.get("export_version") != (matte or {}).get("version"):
        errors.append("复核记录未绑定当前导出版本")
    if (matte or {}).get("background_refinement_version", 0) < 1:
        errors.append("最终背景细化版本尚未完成")
    if clip_id in {"LZ027", "LZ028", "LZ029", "LZ032"} and (matte or {}).get("prop_mask_version", 0) < 2:
        errors.append("最终道具分离版本尚未完成")
    if abs(float(transform.get("actual_reference_height_pixels", 0)) - 840) > 2:
        errors.append("基准人物身高尚未统一为840像素")
    if record["reviewed_frame_count"] != clip["frame_count"]:
        errors.append("复核帧数未覆盖全部源帧")
    if not transform.get("reference_frame") or record["reference_frame"] != transform.get("reference_frame"):
        errors.append("复核基准帧与当前导出不一致")
    if not record["export_completed_at"] or record["export_completed_at"] != (matte or {}).get("completed_at"):
        errors.append("复核记录对应旧版导出")
    page_manifest_path = root / "审阅" / "透明全帧" / clip_id / "review_manifest.json"
    page_manifest = read_json(page_manifest_path) if page_manifest_path.exists() else {}
    expected_pages = page_manifest.get("pages", [])
    fingerprint = page_manifest.get("fingerprint", {})
    if (not expected_pages or page_manifest.get("frame_count") != clip["frame_count"] or
            fingerprint.get("completed_at") != (matte or {}).get("completed_at") or
            fingerprint.get("transform") != transform or fingerprint.get("export_version") != (matte or {}).get("version")):
        errors.append("透明联系页未对应当前完整导出")
    page_count = (clip["frame_count"] + 29) // 30
    canvas_pages, detail_pages = page_manifest.get("canvas_pages", []), page_manifest.get("detail_pages", [])
    if (fingerprint.get("layout_version", 0) < 4 or len(canvas_pages) != page_count or
            len(detail_pages) != page_count or set(expected_pages) != set(canvas_pages + detail_pages)):
        errors.append("全画布与全部组件近景联系页未完整生成")
    if page_manifest.get("empty_frames"):
        errors.append("存在完全空白的透明人物帧")
    if not set(expected_pages).issubset(set(record["reviewed_pages"])):
        errors.append("透明人工复核未覆盖全部联系页")
    if any(not (root / safe_relative(page, root)).is_file() for page in record["reviewed_pages"]):
        errors.append("透明复核联系页缺失")
    if errors and not partial:
        raise ValueError(f"{clip_id} transparent manual QA is not current: {'; '.join(errors)}")
    if not partial and record["status"] == "需修正":
        raise ValueError(f"{clip_id} transparent export requires correction: {record['issues']}")
    return {**record, "current": not errors, "validation_issues": errors}


def merge_assets(root: Path, partial: bool) -> dict:
    manifest = read_json(root / "索引" / "manifest.json")
    clips = manifest["clips"]
    clip_ids = [clip["id"] for clip in clips]
    if len(clip_ids) != len(set(clip_ids)):
        raise ValueError("Duplicate IDs in manifest")
    if not partial and set(clip_ids) != EXPECTED_IDS:
        raise ValueError(f"Strict mode requires exactly LZ001-LZ044; missing={sorted(EXPECTED_IDS-set(clip_ids))}")
    notes = {}
    for filename in NOTE_FILES:
        path = root / "索引" / filename
        if not path.exists():
            if not partial:
                raise ValueError(f"Missing reviewed notes: {filename}")
            continue
        for note in read_json(path):
            if note["id"] in notes:
                raise ValueError(f"Duplicate reviewed note: {note['id']}")
            notes[note["id"]] = note
    if set(notes) - set(clip_ids):
        raise ValueError("Notes contain IDs absent from manifest")
    if not partial and set(notes) != EXPECTED_IDS:
        raise ValueError(f"Incomplete reviewed notes: {sorted(EXPECTED_IDS-set(notes))}")
    transparent_reviews = {}
    for path in sorted((root / "索引").glob(TRANSPARENT_REVIEW_GLOB)):
        records = read_json(path)
        if not isinstance(records, list):
            raise ValueError(f"Transparent manual QA must be an array: {path.name}")
        for record in records:
            if record["id"] in transparent_reviews:
                previous = transparent_reviews[record["id"]]["record_file"]
                raise ValueError(f"Duplicate transparent manual QA: {record['id']} in {previous} and {path.name}")
            transparent_reviews[record["id"]] = {**record, "record_file": path.relative_to(root).as_posix()}
    if set(transparent_reviews) - set(clip_ids):
        raise ValueError("Transparent manual QA contains IDs absent from manifest")
    transitions_file = root / "索引" / "transitions.json"
    transition_raw = read_json(transitions_file) if transitions_file.exists() else {}
    transitions = normalize_transitions(transition_raw, root)
    loops = normalize_transitions(transition_raw.get("loops", []), root) if isinstance(transition_raw, dict) else []
    loop_by_id = {}
    for loop in loops:
        if loop["source"] != loop["target"] or loop["source"] in loop_by_id:
            raise ValueError("Loop review must contain one self transition for each clip")
        loop_by_id[loop["source"]] = loop
    if not partial and loops and set(loop_by_id) != EXPECTED_IDS:
        raise ValueError("Independent loop reviews do not cover all 44 clips")
    audio_file = root / "索引" / "audio_audit.json"
    audio_raw = read_json(audio_file) if audio_file.exists() else []
    audio_records = audio_raw.get("clips", []) if isinstance(audio_raw, dict) else audio_raw
    audio_by_id = {record["id"]: record for record in audio_records}
    assets = []
    for clip in clips:
        clip_id = clip["id"]
        count = clip.get("frame_count", 0)
        if not partial and (clip.get("status") != "complete" or count <= 0):
            raise ValueError(f"{clip_id} source decoding is not complete")
        original_video = existing_relative(clip.get("original_path"), root)
        if not partial and (not original_video or digest_file(root / original_video) != clip["sha256"]):
            raise ValueError(f"{clip_id} preserved original video is missing or has a different SHA256")
        note = notes.get(clip_id)
        if note:
            validate_note(note, clip, root)
        matte_file = root / "人物透明序列" / clip_id / "metadata.json"
        matte = read_json(matte_file) if matte_file.exists() else None
        matte_complete = bool(matte and matte.get("status") == "complete")
        if not partial and not matte_complete:
            raise ValueError(f"{clip_id} transparent sequence is not complete")
        if matte_complete:
            if matte.get("frame_count") != count or matte.get("processed_frame_count", count) != count:
                raise ValueError(f"{clip_id} transparent frame count mismatch")
            if matte.get("source_sha256") != clip["sha256"]:
                raise ValueError(f"{clip_id} transparent metadata source SHA mismatch")
            if len(matte.get("frames", [])) != count:
                raise ValueError(f"{clip_id} transparent frame metadata coverage mismatch")
        matte_review = transparent_review(transparent_reviews.get(clip_id), clip, matte, root, partial)
        prop_directory = root / "道具透明序列" / clip_id
        prop_sequence = prop_directory.relative_to(root).as_posix() + "/" if prop_directory.is_dir() else None
        prop_count = len(list(prop_directory.glob("frame_*.png"))) if prop_sequence else 0
        if not partial and clip_id in {"LZ027", "LZ028", "LZ029", "LZ032"}:
            if prop_count != count or any(not (prop_directory / f"frame_{i:06d}.png").is_file() for i in range(1, count + 1)):
                raise ValueError(f"{clip_id} separate prop layer is not complete")
        matte_frames = {record["frame"]: record for record in (matte or {}).get("frames", [])}
        frames = []
        for record in clip.get("frames", []):
            frame_number = record["frame"]
            original_frame = existing_relative(record["path"], root)
            rgba_record = matte_frames.get(frame_number, {})
            transparent = existing_relative(rgba_record.get("transparent_path"), root)
            if not partial and (not original_frame or not transparent):
                raise ValueError(f"{clip_id} missing source/transparent PNG for frame {frame_number}")
            frames.append({"frame": frame_number, "time_sec": record.get("time_sec"),
                           "duration_sec": record.get("duration_sec"), "source_path": original_frame,
                           "transparent_path": transparent, "bbox": rgba_record.get("bbox"),
                           "flags": rgba_record.get("flags", []), "source_edge_touch": rgba_record.get("source_edge_touch", [])})
        if not partial and (len(frames) != count or [f["frame"] for f in frames] != list(range(1, count + 1))):
            raise ValueError(f"{clip_id} non-contiguous source frame metadata")
        frame_by_number = {record["frame"]: record for record in frames}
        segments = []
        for segment in (note or {}).get("action_segments", []):
            value = dict(segment)
            value["start_time_sec"] = frame_by_number[value["start_frame"]].get("time_sec")
            value["end_time_sec"] = frame_by_number[value["end_frame"]].get("time_sec")
            segments.append(value)
        asset = {key: value for key, value in (note or {}).items() if key not in {"reviewed_pages", "action_segments"}}
        asset.update({
            "id": clip_id, "short_name": (note or {}).get("short_name", "待标注"),
            "source_filename": clip["source_name"], "sha256": clip["sha256"],
            "source_bytes": clip["source_bytes"], "original_video": original_video,
            "named_video": named_copy(clip, note, root), "duplicate_of": clip.get("duplicate_of"),
            "frame_count": count, "fps": clip.get("fps"), "nominal_fps": clip.get("nominal_fps"),
            "duration_sec": clip.get("duration_sec"), "width": clip.get("width"), "height": clip.get("height"),
            "has_audio_track": clip.get("has_audio_track", bool(clip.get("audio_stream_count", 0))),
            "audio_streams": clip.get("audio_streams", []), "sound_status": clip.get("sound_status", "not_checked"),
            "audio_audit": audio_by_id.get(clip_id),
            "appearance_group": (note or {}).get("appearance_group", "未分组"),
            "review_status": "全帧已阅" if note else "待阅览",
            "reviewed_frame_count": (note or {}).get("reviewed_frame_count", 0),
            "source_review_pages": clip.get("review", {}).get("all_frame_pages", []),
            "source_overview": existing_relative(clip.get("review", {}).get("overview"), root),
            "source_endpoints": existing_relative(clip.get("review", {}).get("endpoints"), root),
            "transparent_sequence": f"人物透明序列/{clip_id}/" if matte else None,
            "transparent_metadata": matte_file.relative_to(root).as_posix() if matte_file.exists() else None,
            "transparent_status": (matte or {}).get("status", "pending"),
            "transparent_review_status": "manual_QA_complete" if matte_review["current"] else "manual_QA_pending",
            "transparent_metadata_review_status": (matte or {}).get("review_status", "pending"),
            "transparent_manual_review": matte_review,
            "transparent_review_pages": matte_review.get("reviewed_pages", []),
            "checkerboard_preview": existing_relative((matte or {}).get("checkerboard_preview"), root),
            "transparent_video": existing_relative((matte or {}).get("transparent_video"), root),
            "prop_sequence": prop_sequence, "prop_frame_count": prop_count,
            "prop_layer_note": (matte or {}).get("prop_layer_note"),
            "export_version": (matte or {}).get("version"), "export_completed_at": (matte or {}).get("completed_at"),
            "webm_validation": (matte or {}).get("webm_validation"),
            "transform": (matte or {}).get("transform"),
            "matte_quality": {key: (matte or {}).get(key) for key in ("source_crop_frames", "anomaly_frames", "no_generated_pixels", "alpha_method", "qa_samples")},
            "frames": frames, "action_segments": segments,
            "transitions_outgoing": [edge for edge in transitions if edge["source"] == clip_id],
            "transitions_incoming": [edge for edge in transitions if edge["target"] == clip_id],
            "loop_review": loop_by_id.get(clip_id),
        })
        asset["source_quality_notes"] = list((note or {}).get("quality_notes", []))
        asset["transparent_quality_notes"] = list(matte_review.get("issues", [])) if matte_review["current"] else []
        asset["quality_notes"] = list(dict.fromkeys(asset["source_quality_notes"] + [
            f"透明全帧复核（{matte_review['status']}）：{issue}" for issue in asset["transparent_quality_notes"]
        ]))
        source_loop_rating = (note or {}).get("loop_rating", "待标注")
        independent_loop_rating = (loop_by_id.get(clip_id) or {}).get("loop_rating", (loop_by_id.get(clip_id) or {}).get("rating"))
        asset["loop_rating_source_notes"] = source_loop_rating
        asset["loop_rating_independent_review"] = independent_loop_rating
        severity = {"可直接循环": 0, "需过渡": 1, "不适合": 2}
        if source_loop_rating in severity and independent_loop_rating in severity and source_loop_rating != independent_loop_rating:
            asset["loop_rating"] = max((source_loop_rating, independent_loop_rating), key=severity.get)
            asset["loop_rating_reconciliation"] = "源动作标注与独立首尾复核结论不同，调用筛选采用较保守评级；两份证据均保留。"
        assets.append(asset)
    lookup = {asset["id"]: asset for asset in assets}
    canvas_sizes = {tuple(asset["transform"]["canvas_size"]) for asset in assets if asset.get("transform")}
    if not partial and len(canvas_sizes) != 1:
        raise ValueError("Final transparent exports must share one common canvas size")
    for edge in transitions + loops:
        for endpoint, field in (("source", "source_frame"), ("target", "target_frame")):
            number = edge.get(field)
            if number is not None and not 1 <= int(number) <= lookup[edge[endpoint]]["frame_count"]:
                raise ValueError(f"Transition has invalid {field}: {edge}")
        alignment = edge.get("normalized_alignment")
        if alignment:
            source, target = lookup[edge["source"]], lookup[edge["target"]]
            alignment["current"] = bool(source["export_completed_at"] and target["export_completed_at"] and
                                        alignment.get("source_export_completed_at") == source["export_completed_at"] and
                                        alignment.get("target_export_completed_at") == target["export_completed_at"] and
                                        alignment.get("comparison_path"))
        if not partial and (not alignment or not alignment["current"]):
            raise ValueError(f"{edge['source']} -> {edge['target']} lacks placement aligned to current transparent exports")
    return {
        "schema_version": 1, "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "mode": "partial" if partial else "complete", "clip_count": len(assets),
        "source_frame_count": sum(asset["frame_count"] for asset in assets),
        "reviewed_clip_count": sum(asset["review_status"] == "全帧已阅" for asset in assets),
        "reviewed_frame_count": sum(asset["reviewed_frame_count"] for asset in assets),
        "transparent_complete_clip_count": sum(asset["transparent_status"] == "complete" for asset in assets),
        "transparent_reviewed_clip_count": sum(asset["transparent_manual_review"]["current"] for asset in assets),
        "transparent_reviewed_frame_count": sum(asset["transparent_manual_review"].get("reviewed_frame_count", 0)
                                                for asset in assets if asset["transparent_manual_review"]["current"]),
        "source_page_count": sum(len(asset["source_review_pages"]) for asset in assets),
        "common_canvas_size": list(next(iter(canvas_sizes))) if len(canvas_sizes) == 1 else None,
        "character_reference_height_px": 840,
        "transitions": transitions, "loop_reviews": loops, "assets": assets,
    }


HTML_TEMPLATE = r'''<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>丽兹动画素材库</title><style>
:root{color-scheme:light;--ink:#202337;--muted:#667087;--line:#dee3ef;--accent:#6850b8;--bg:#f4f5fb}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:15px/1.65 "Microsoft YaHei","PingFang SC",system-ui,sans-serif}a{color:var(--accent);text-decoration:none}a:hover{text-decoration:underline}button,select,input{font:inherit}button,select{cursor:pointer}button{background:#fff;border:1px solid var(--line);border-radius:7px;padding:5px 10px}button:hover{border-color:var(--accent)}header{padding:28px 32px 20px;background:#fff;border-bottom:1px solid var(--line)}h1{margin:0;font-size:28px;letter-spacing:.04em}header p{margin:7px 0;color:var(--muted)}.wrap{max-width:1500px;margin:auto;padding:20px 28px}.toolbar{display:flex;gap:10px;flex-wrap:wrap;padding:14px;background:#fff;border:1px solid var(--line);border-radius:12px;position:sticky;top:0;z-index:5;box-shadow:0 3px 10px #20233708}.toolbar input{flex:1;min-width:240px;padding:8px 12px;border:1px solid var(--line);border-radius:7px}.toolbar select{padding:8px;border:1px solid var(--line);border-radius:7px;max-width:230px}.count{padding:12px 3px;color:var(--muted)}.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(370px,1fr));gap:20px;align-items:start}.card{background:#fff;border:1px solid var(--line);border-radius:14px;overflow:hidden;scroll-margin-top:100px}.card.hidden{display:none}.card:target{outline:3px solid #b3a3e4}.heading{padding:16px 18px 10px}.heading h2{font-size:21px;margin:0 0 6px}.id{font-size:13px;color:var(--muted);font-weight:500}.meta{font-size:13px;color:var(--muted)}.badges{display:flex;gap:5px;flex-wrap:wrap;margin:10px 0 0}.badge{font-size:12px;padding:2px 7px;border-radius:5px;background:#f0edf9;color:#594391}.badge.good{background:#e4f3ed;color:#276c50}.badge.warn{background:#fff3df;color:#865b15}.badge.gray{background:#eceef3;color:#656d80}.player{background:#edf0f7}.player video{display:block;width:100%;height:270px;object-fit:contain}.player-tools{padding:9px 14px;background:#fafbfe;border-block:1px solid var(--line);display:flex;align-items:center;gap:8px;flex-wrap:wrap;font-size:13px}.player-tools select{border:1px solid var(--line);padding:4px;border-radius:5px;max-width:180px}.content{padding:14px 18px 18px}.content p{margin:0 0 12px}.links{display:flex;flex-wrap:wrap;gap:6px 12px;font-size:13px;margin:12px 0}.tag{display:inline-block;color:#594391;background:#f3f0fa;padding:1px 7px;border-radius:5px;margin:0 4px 5px 0;font-size:12px}.section-title{font-weight:650;font-size:14px;margin:15px 0 6px}.ends{display:grid;grid-template-columns:1fr 1fr;gap:9px}.ends img{display:block;width:100%;height:160px;object-fit:contain;border:1px solid var(--line);border-radius:7px}.ends figcaption{font-size:12px;color:var(--muted);margin-top:3px}.ends figure{margin:0}.checker{background-color:#f9f9fc;background-image:linear-gradient(45deg,#dfe2eb 25%,transparent 25%),linear-gradient(-45deg,#dfe2eb 25%,transparent 25%),linear-gradient(45deg,transparent 75%,#dfe2eb 75%),linear-gradient(-45deg,transparent 75%,#dfe2eb 75%);background-size:24px 24px;background-position:0 0,0 12px,12px -12px,-12px 0}.segments{list-style:none;margin:0;padding:0}.segments li{font-size:13px;border-left:3px solid #d8d0eb;padding:5px 9px;margin:7px 0;background:#faf9fd}.segments li.reuse{border-left-color:#67a68c}.range{font-variant-numeric:tabular-nums;color:#596379;font-size:12px}.quality{font-size:13px;color:#755725;background:#fff9ef;padding:9px 12px;border-radius:6px}.quality ul{margin:0;padding-left:18px}.quality .label{font-weight:650}.transition{font-size:13px;padding:6px 8px;border:1px solid var(--line);border-radius:6px;margin:5px 0}.transition .sub{display:block;font-size:12px;color:var(--muted)}details{margin-top:14px;border-top:1px solid var(--line);padding-top:9px}summary{font-weight:600;font-size:14px;cursor:pointer}.inspector{margin-top:10px}.inspector img{display:block;width:100%;height:370px;object-fit:contain;border:1px solid var(--line);border-radius:7px}.inspector input[type=range]{width:100%;accent-color:var(--accent)}.frame-controls{display:flex;gap:6px;align-items:center;justify-content:space-between;flex-wrap:wrap;margin:8px 0}.frame-controls select{max-width:165px;border:1px solid var(--line);padding:5px;border-radius:5px}.frame-label{font-size:12px;font-variant-numeric:tabular-nums;color:var(--muted)}.source-name{word-break:break-all;font-size:12px;color:var(--muted)}.banner{padding:10px 14px;background:#fff0d8;border:1px solid #edcc92;border-radius:8px;margin:0 0 15px;color:#825917}.empty{padding:30px;background:#fff;border-radius:10px;color:var(--muted)}footer{padding:25px 10px;color:var(--muted);font-size:12px;text-align:center}@media(max-width:700px){header{padding:20px}.wrap{padding:15px}.grid{grid-template-columns:1fr}.toolbar{position:static}.toolbar input{min-width:100%}.player video{height:240px}}
</style></head><body><header><h1>丽兹动画素材库</h1><p id="intro"></p><nav><a href="素材命名索引.txt">素材命名索引</a> · <a href="兼用卡索引.txt">兼用卡索引</a> · <a href="使用说明.txt">使用说明</a> · <a href="索引/assets.json">结构化素材索引</a> · <a href="索引/transitions.json" id="transition-file">首尾衔接记录</a>__COLOUR_SAMPLE_LINK__</nav></header>
<main class="wrap"><div id="banner"></div><div class="toolbar"><input id="search" type="search" placeholder="搜索名称、标签、动作、原文件名…" aria-label="搜索素材"><select id="reuse" aria-label="兼用卡筛选"><option value="">全部兼用评级</option><option>推荐</option><option>有限</option><option>不推荐</option></select><select id="loop" aria-label="循环筛选"><option value="">全部循环评级</option><option>可直接循环</option><option>需过渡</option><option>不适合</option></select><select id="appearance" aria-label="外观筛选"><option value="">全部外观组</option></select><button id="reset">重置</button></div><div class="count" id="count"></div><div class="grid" id="grid"></div><div id="empty" class="empty" hidden>没有匹配的素材。</div><footer>相对路径离线素材库 · PNG 序列为人物透明主素材 · 原视频与命名视频保留原始内容</footer></main>
<script id="asset-data" type="application/json">__ASSET_JSON__</script><script>
"use strict";
const data=JSON.parse(document.getElementById('asset-data').textContent),assets=data.assets,byId=new Map(assets.map(a=>[a.id,a]));
const e=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const url=p=>String(p??'').split('/').map(encodeURIComponent).join('/');
const t=v=>v==null?'未知':Number(v).toFixed(3)+'s';
const sound=a=>a.audio_audit?.status==='signal_present'?(a.audio_audit.listened?'原音轨有信号':'原音轨有信号，声音内容未审听'):(a.has_audio_track?'原视频含音轨，声音内容未审听':'原视频无音轨');
const matteQA=a=>a.transparent_status!=='complete'?'人物分离待完成':!a.transparent_manual_review?.current?(a.transparent_manual_review?.export_completed_at?'透明复核已过期':'透明质量待全帧复核'):'透明全帧复核：'+a.transparent_manual_review.status;
const link=(path,label)=>path?`<a href="${e(url(path))}" target="_blank" rel="noopener">${e(label)}</a>`:'';
const framePath=(a,index,mode='transparent')=>a.frames[index]?.[mode==='source'?'source_path':'transparent_path']||a.frames[index]?.source_path||a.frames[index]?.transparent_path||'';
function alignmentHTML(x){const a=x.normalized_alignment;if(!a)return '<span class="sub">透明整段对齐待完成</span>';if(!a.current)return '<span class="sub">透明整段对齐记录已过期，需按当前导出重算</span>';const d=a.target_translation_delta_px||[];return `<span class="sub">透明整段对齐位移：dx ${Number(d[0]).toFixed(2)} / dy ${Number(d[1]).toFixed(2)} px ${link(a.comparison_path,'透明端点对照')}<br>脚位对齐不等于姿势或速度无缝。${a.target_motion_union_outside_canvas_after_translation?'平移后整段动作会超出原画布，合成时需扩大画布。':''}</span>`}
function transitionHTML(edges,dir){if(!edges.length)return '<span class="meta">暂无记录</span>';return edges.map(x=>{const other=dir==='out'?x.target:x.source;const image=x.comparison_image||x.comparison_path||x.preview_path;return `<div class="transition">${dir==='out'?'→':'←'} <a href="#${e(other)}" data-jump="${e(other)}">${e(other)} ${e(byId.get(other)?.short_name||'')}</a> <span class="badge ${x.verified?'good':'warn'}">${e(x.rating)} · ${x.verified?'已核验':'未核验'}</span><span class="sub">#${e(x.source_frame??'末帧')} → #${e(x.target_frame??'首帧')} ${e(x.reason)} ${image?link(image,'原端点对照'):''}</span>${x.notes?`<span class="sub">${e(Array.isArray(x.notes)?x.notes.join('；'):x.notes)}</span>`:''}${alignmentHTML(x)}</div>`}).join('')}
function loopReviewHTML(a){const x=a.loop_review;if(!x)return '<p class="meta">独立首尾复核待完成。</p>';return `<div class="transition">独立首尾复核：<span class="badge ${x.verified?'good':'warn'}">${e(a.loop_rating_independent_review)} · ${x.verified?'已核验':'未核验'}</span><span class="sub">源动作标注：${e(a.loop_rating_source_notes)}；${e(x.reason)} ${link(x.comparison_path,'原首尾对照')}</span>${a.loop_rating_reconciliation?`<span class="sub">${e(a.loop_rating_reconciliation)}</span>`:''}${alignmentHTML(x)}</div>`}
function card(a){const defaultVideo=a.checkerboard_preview||a.original_video;const options=[[a.checkerboard_preview,'checker','棋盘人物预览'],[a.original_video,'original','原始视频'],[a.transparent_video,'alpha','透明 WebM']].filter(x=>x[0]);const first=framePath(a,0),last=framePath(a,a.frames.length-1);const reusable=(a.reusable_tags||[]).map(x=>`<span class="tag">${e(x)}</span>`).join('');const segments=(a.action_segments||[]).map(s=>`<li class="${s.reuse_suitable?'reuse':''}"><span class="range">#${s.start_frame}–#${s.end_frame} · ${t(s.start_time_sec)}–${t(s.end_time_sec)}${s.reuse_suitable?' · 可兼用':''}</span><br>${e(s.description)}</li>`).join('');const quality=[...(a.quality_notes||[])];if(a.matte_quality?.source_crop_frames?.length)quality.push('原始人物触边帧：'+a.matte_quality.source_crop_frames.join(', '));if(a.matte_quality?.anomaly_frames?.length)quality.push('分离需复核帧：'+a.matte_quality.anomaly_frames.join(', '));const alphaStatus=a.transparent_status==='complete'?'透明序列完整':'透明序列待完成';const poster=first?`poster="${e(url(first))}"`:'';return `<article class="card" id="${e(a.id)}"><div class="heading"><h2><span class="id">${e(a.id)}</span> ${e(a.short_name)}</h2><div class="meta">${t(a.duration_sec)} · ${a.frame_count} 帧 · ${a.width??'?'}×${a.height??'?'} · ${e(a.appearance_group)}</div><div class="badges"><span class="badge ${a.reusable_rating==='推荐'?'good':'gray'}">兼用：${e(a.reusable_rating||'待标注')}</span><span class="badge ${a.loop_rating==='可直接循环'?'good':'gray'}">循环：${e(a.loop_rating||'待标注')}</span><span class="badge ${a.review_status==='全帧已阅'?'good':'warn'}">${e(a.review_status)}</span><span class="badge ${a.transparent_status==='complete'?'good':'warn'}">${alphaStatus}</span><span class="badge ${a.transparent_manual_review?.current&&a.transparent_manual_review.status==='通过'?'good':'warn'}">${e(matteQA(a))}</span></div></div><div class="player checker"><video controls preload="none" playsinline ${poster} ${defaultVideo?`src="${e(url(defaultVideo))}"`:''}></video></div><div class="player-tools"><label>播放 <select data-role="videoMode">${options.map(x=>`<option value="${e(url(x[0]))}">${e(x[2])}</option>`).join('')}</select></label><span class="meta">${e(sound(a))}</span></div><div class="content"><p>${e(a.summary||'动作内容待逐帧阅览。')}</p><div>${reusable}</div><div class="links">${link(a.named_video,'简名视频')}${link(a.original_video,'原始视频')}${link(a.checkerboard_preview,'棋盘预览')}${link(a.transparent_video,'透明 WebM')}${a.transparent_sequence?`<a href="${e(url(a.transparent_sequence))}">透明 PNG 文件夹</a>`:''}${a.prop_sequence?`<a href="${e(url(a.prop_sequence))}">独立道具 PNG（${a.prop_frame_count} 帧）</a>`:''}${link(a.transparent_metadata,'分离元数据')}${link(a.source_overview,'概览页')}${link(a.source_endpoints,'首尾 8 帧')}</div><div class="section-title">首尾姿态</div><div class="ends"><figure>${first?`<a href="${e(url(first))}" target="_blank" rel="noopener"><img loading="lazy" class="checker" src="${e(url(first))}" alt="${e(a.id)} 首帧"></a>`:''}<figcaption>首帧 · ${e(a.facing_start||'待标注')}</figcaption></figure><figure>${last?`<a href="${e(url(last))}" target="_blank" rel="noopener"><img loading="lazy" class="checker" src="${e(url(last))}" alt="${e(a.id)} 末帧"></a>`:''}<figcaption>末帧 · ${e(a.facing_end||'待标注')}</figcaption></figure></div><p class="meta">起：${e(a.start_pose||'待标注')}<br>止：${e(a.end_pose||'待标注')}</p><p class="meta">源动作循环说明：${e(a.loop_reason||'待标注')}</p>${loopReviewHTML(a)}<div class="section-title">动作与可兼用区间</div><ul class="segments">${segments||'<li>待标注</li>'}</ul><div class="section-title">可接后续</div>${transitionHTML(a.transitions_outgoing,'out')}<details><summary>可接前序（${a.transitions_incoming.length}）</summary>${transitionHTML(a.transitions_incoming,'in')}</details>${a.prop_sequence?'<p class="meta">人物序列已经保留可见帽子。独立道具层供单独调用，勿在同一位置再叠加一次帽子。</p>':''}<div class="section-title">实际质量备注</div><div class="quality"><ul>${quality.map(q=>`<li>${e(q)}</li>`).join('')||'<li>暂无人工质量备注</li>'}</ul><div class="meta">分离复核：${e(matteQA(a))}${a.transparent_manual_review?.current?` · ${a.transparent_manual_review.reviewed_frame_count} 帧 · 基准帧 #${a.transparent_manual_review.reference_frame}<br>${e(a.transparent_manual_review.summary)}`:`<br>${e((a.transparent_manual_review?.validation_issues||[]).join('；'))}`}</div></div><details><summary>逐帧查看 · ${a.frame_count} 帧</summary><div class="inspector"><img class="checker" loading="lazy" ${first?`src="${e(url(first))}"`:''} alt="${e(a.id)} 当前帧"><div class="frame-controls"><select data-role="frameMode"><option value="transparent">标准透明人物</option><option value="source">原始完整画面</option></select><button data-role="prev" aria-label="上一帧">← 前一帧</button><button data-role="next" aria-label="下一帧">后一帧 →</button></div><input data-role="frameRange" type="range" min="1" max="${Math.max(a.frame_count,1)}" value="1" aria-label="${e(a.id)} 帧位置"><div class="frame-label">#000001 / ${a.frame_count} · ${t(a.frames[0]?.time_sec)}</div><div class="links"><a data-role="currentFrame" href="${e(url(first))}" target="_blank" rel="noopener">打开当前 PNG</a>${a.source_review_pages.map((p,i)=>link(p,'原图全帧页 '+(i+1))).join('')}${(a.transparent_review_pages||[]).map((p,i)=>link(p,'透明全帧页 '+(i+1))).join('')}</div></div></details><details><summary>原文件映射与尺度</summary><p class="source-name">原文件：${e(a.source_filename)}<br>SHA256：${e(a.sha256)}</p><p class="meta">${a.transform?`标准画布 ${(a.transform.canvas_size||[]).join('×')}；基准人物高 ${a.transform.target_character_height} px；同片固定缩放 ${Number(a.transform.scale).toFixed(4)}${a.transform.scale_reduced_to_fit?'（为完整容纳动作减小缩放）':''}`:'人物标准化待完成'}<br>每帧 PNG 对应一个源帧，精确时序使用索引中的 time_sec。</p></details></div></article>`}
document.getElementById('intro').textContent=`${data.clip_count} 段视频 · ${data.source_frame_count.toLocaleString()} 个原帧 · ${data.reviewed_clip_count} 段全帧已阅 · ${data.transparent_complete_clip_count} 段透明序列完整 · ${data.transparent_reviewed_clip_count} 段透明全帧已复核`;
if(data.mode==='partial')document.getElementById('banner').innerHTML='<div class="banner">预览阶段：阅览标注或人物分离仍有项目未完成，以下状态按实际文件显示。</div>';
if(!data.transitions.length)document.getElementById('transition-file').hidden=true;
const grid=document.getElementById('grid');grid.innerHTML=assets.map(card).join('');
const appearance=document.getElementById('appearance');[...new Set(assets.map(a=>a.appearance_group))].sort().forEach(value=>{const option=document.createElement('option');option.value=value;option.textContent=value;appearance.append(option)});
for(const a of assets){const node=document.getElementById(a.id);const video=node.querySelector('video');node.querySelector('[data-role=videoMode]').addEventListener('change',ev=>{video.pause();video.src=ev.target.value;video.load()});const slider=node.querySelector('[data-role=frameRange]'),mode=node.querySelector('[data-role=frameMode]'),image=node.querySelector('.inspector img'),label=node.querySelector('.frame-label'),current=node.querySelector('[data-role=currentFrame]');function update(){const index=Number(slider.value)-1,record=a.frames[index],path=framePath(a,index,mode.value);if(path){image.src=url(path);current.href=url(path);current.hidden=false}else{image.removeAttribute('src');current.hidden=true}label.textContent=`#${String(index+1).padStart(6,'0')} / ${a.frame_count} · ${t(record?.time_sec)}${record?.flags?.length?' · 标记：'+record.flags.join(', '):''}`;node.querySelector('[data-role=prev]').disabled=index<=0;node.querySelector('[data-role=next]').disabled=index>=a.frames.length-1}slider.addEventListener('input',update);mode.addEventListener('change',update);node.querySelector('[data-role=prev]').addEventListener('click',()=>{slider.value=Math.max(1,Number(slider.value)-1);update()});node.querySelector('[data-role=next]').addEventListener('click',()=>{slider.value=Math.min(a.frame_count,Number(slider.value)+1);update()})}
const search=document.getElementById('search'),reuse=document.getElementById('reuse'),loop=document.getElementById('loop');function filter(){const q=search.value.trim().toLocaleLowerCase();let visible=0;for(const a of assets){const text=[a.id,a.short_name,a.summary,a.source_filename,a.appearance_group,...(a.reusable_tags||[]),...(a.action_segments||[]).map(x=>x.description)].join(' ').toLocaleLowerCase();const show=(!q||text.includes(q))&&(!reuse.value||a.reusable_rating===reuse.value)&&(!loop.value||a.loop_rating===loop.value)&&(!appearance.value||a.appearance_group===appearance.value);document.getElementById(a.id).classList.toggle('hidden',!show);if(show)visible++}document.getElementById('count').textContent=`显示 ${visible} / ${assets.length} 段`;document.getElementById('empty').hidden=visible!==0}
[search,reuse,loop,appearance].forEach(x=>x.addEventListener(x===search?'input':'change',filter));function reset(){search.value=reuse.value=loop.value=appearance.value='';filter()}document.getElementById('reset').addEventListener('click',reset);document.addEventListener('click',ev=>{const a=ev.target.closest('[data-jump]');if(a){reset();document.getElementById(a.dataset.jump)?.scrollIntoView({behavior:'smooth',block:'start'})}});filter();
</script></body></html>'''


def write_text_indexes(root: Path, catalog: dict):
    common_canvas = catalog.get("common_canvas_size")
    canvas_label = "×".join(str(value) for value in common_canvas) if common_canvas else "元数据记录的统一"
    names = ["丽兹动画素材命名索引", f"视频 {catalog['clip_count']} 段；原帧 {catalog['source_frame_count']} 帧。",
             "以下帧号从 1 开始，时间是相对原视频首帧的 PTS。", ""]
    reuse = ["丽兹动画兼用卡索引", "只列人工阅览中明确标为可兼用的原帧区间；起止帧均包含在内。", ""]
    for asset in catalog["assets"]:
        duration = asset.get('duration_sec')
        duration_text = f'{duration:.3f}' if duration is not None else '未知'
        manual_review = asset["transparent_manual_review"]
        qa_status = manual_review["status"] if manual_review["current"] else "待复核/旧记录已过期"
        qa_issues = manual_review.get("issues", []) if manual_review["current"] else manual_review.get("validation_issues", [])
        names.extend([f"{asset['id']}  {asset['short_name']}  {duration_text} 秒 / {asset['frame_count']} 帧",
                      f"外观：{asset['appearance_group']}；兼用：{asset.get('reusable_rating', '待标注')}；循环：{asset.get('loop_rating', '待标注')}",
                      f"原文件名：{asset['source_filename']}", f"简名视频：{asset.get('named_video') or '待标注'}",
                      f"原始视频：{asset.get('original_video') or '待复制'}", f"透明序列：{asset.get('transparent_sequence') or '待完成'}",
                      f"动作：{asset.get('summary', '待标注')}", f"起姿：{asset.get('start_pose', '待标注')}",
                      f"落姿：{asset.get('end_pose', '待标注')}", f"循环：{asset.get('loop_reason', '待标注')}",
                      "质量：" + "；".join(asset.get("quality_notes", [])),
                      f"透明全帧复核：{qa_status}；" + "；".join(qa_issues),
                      "透明复核说明：" + (manual_review.get("summary", "") if manual_review["current"] else "等待当前导出的全帧人工复核")])
        for edge in asset["transitions_outgoing"]:
            names.append(f"可接：{edge['target']}（{edge.get('rating', '未分级')}，{'已核验' if edge['verified'] else '未核验'}）{edge.get('reason', '')}")
            alignment = edge.get("normalized_alignment", {})
            if alignment.get("current"):
                names.append(f"后片整段平移 dx/dy：{alignment['target_translation_delta_px']} 像素；脚位对齐不等于姿势/速度无缝；对照：{alignment.get('comparison_path', '')}")
        if asset.get("loop_review"):
            names.append(f"独立首尾复核：{asset['loop_rating_independent_review']}；源动作标注：{asset['loop_rating_source_notes']}。{asset['loop_review'].get('reason', '')}")
            if asset.get("loop_rating_reconciliation"):
                names.append(asset["loop_rating_reconciliation"])
        if asset.get("prop_sequence"):
            names.append(f"独立道具序列：{asset['prop_sequence']}；人物透明序列已含可见帽子，不要重复叠加。")
        names.append("")
        intervals = [segment for segment in asset["action_segments"] if segment["reuse_suitable"]]
        if intervals:
            reuse.extend([f"{asset['id']}  {asset['short_name']}  兼用评级：{asset.get('reusable_rating', '待标注')}",
                          f"用途：{'、'.join(asset.get('reusable_tags', []))}",
                          f"调用：{asset.get('named_video') or asset.get('original_video')}",
                          f"人物序列：{asset.get('transparent_sequence') or '待完成'}"])
            for interval in intervals:
                start, end = interval.get("start_time_sec"), interval.get("end_time_sec")
                timing = f"{start:.3f}–{end:.3f} 秒（末帧 PTS）" if start is not None and end is not None else "时间戳未知"
                reuse.append(f"帧 {interval['start_frame']}–{interval['end_frame']}；{timing}：{interval['description']}")
            reuse.extend(["质量：" + "；".join(asset.get("quality_notes", [])),
                          f"透明全帧复核：{qa_status}；" + "；".join(qa_issues), ""])
    instructions = [
        "丽兹动画素材库使用说明", "", "双击 index.html 可离线搜索、筛选和查看视频。所有主要调用链接都是素材库内相对路径。",
        "按 LZ001–LZ044 的稳定 ID 调用；短中文名帮助检索，原始长文件名和 SHA256 保存在 索引/assets.json 与 manifest.json。",
        "命名视频 是原片的无改动简名副本或硬链接；原始视频 为只读保留副本；源视频未重命名或改写。请不要直接改写这些保留文件。",
        "电脑上的原素材文件夹另有 00_丽兹素材库入口.html，打开后可进入本项目素材库；如果移动项目，请直接打开新位置的 index.html。",
        "人物透明序列/<ID>/frame_000001.png 起为标准化 RGBA PNG 序列，一张对应一个源帧，帧号从 1 开始。",
        f"最终人物使用同一{canvas_label}透明画布与840像素直立头脚基准高度。同一片所有帧采用固定缩放和平移，保留原运动，不因移动或帽子改变每帧尺度。具体变换见 metadata.json 与 索引/assets.json。",
        "查看动作细节：卡片展开“逐帧查看”，拖动滑块或点前后帧，选择标准透明人物或原始完整画面。",
        "原始全帧 PNG 位于 .cache/frames/<ID>，属于本地审阅缓存；如果未随仓库分发，在项目根目录运行 .venv\\Scripts\\python.exe tools\\restore_source_frames.py --out 丽兹素材库，逐帧核对 SHA/PTS 并重建后即可查看。",
        "仅恢复指定素材可追加 --ids LZ001 LZ003；这条命令读取已保留的原始视频，不重写源文件名或 manifest。",
        "全帧审阅联系页保存在 审阅/全帧/<ID>；overview 是 16 个均匀抽样导航，不能代替全帧页。endpoints 展示首 8 与末 8 帧。",
        "透明导出另有全帧联系页 审阅/透明全帧/<ID>。透明人工复核记录在 索引/transparent_review_*.json，绑定导出完成时间与基准帧；重新导出后旧版复核会显示已过期。",
        "人物预览 是带棋盘背景的普通 MP4，用来查看分离质量；人物透明视频 是带 alpha 的 WebM，播放器兼容性以实际编辑软件为准。PNG 序列是可靠主素材。",
        "精确时序：源片可能使用不等间隔时间戳。索引中的 time_sec 保留每帧源 PTS；不要只按平均 fps 推算动作区间。",
        "兼用卡索引.txt 的起止帧均包含，时间范围右端是末帧的时间戳；收尾持续时间可从下一帧 PTS 或 duration_sec 确定。",
        "首尾衔接关系来自 索引/transitions.json；看评级、外观兼容和核验标记，并按记录的具体帧连接。“需过渡”不等于可直接无缝拼接。",
        "每片保留源动作循环标注与独立首尾复核；结论不同时，页面筛选采用较保守评级，并显示两份记录。",
        "透明整段对齐位移 dx/dy 使用当前导出的脚底位置计算；请对后片整段一起平移，勿逐帧改变尺度。脚位对齐不等于姿势、手位、朝向或运动速度无缝；平移后动作越界时合成工程需扩大画布。",
        "帽子片的人物透明序列已保留画面中的可见帽子，另有 道具透明序列/<ID> 供独立调用；使用人物整层时不要在同一位置重复叠加帽子。",
        "透明分离保留画面中可见人物，没有生成补画；原片已裁掉或被遮挡的部分不能由分离恢复。查看质量备注和异常帧再调用。",
        "原视频保留原音轨。索引/audio_audit.json 记录音频信号审计；存在非零信号的片段标为“原音轨有信号，声音内容未审听”。信号检测不等于听觉内容审核。",
        "索引/assets.json 是可供脚本调用的合并数据；原始解码、人工动作标注、人物分离元数据分别保存在 索引/manifest.json、notes_*.json、每片 metadata.json。",
        "重新生成页面：在项目目录运行 .venv\\Scripts\\python.exe tools\\render_asset_library.py --out 丽兹素材库。最终模式核对全部 44 段、源全帧阅览覆盖、透明序列和当前透明导出的全帧人工复核；有“需修正”项目不能生成完整模式。--partial 仅生成明确标注的工作预览。",
        "", f"当前页面模式：{'工作预览' if catalog['mode'] == 'partial' else '完整素材库'}；源全帧已阅 {catalog['reviewed_clip_count']} / {catalog['clip_count']} 段；透明序列完整 {catalog['transparent_complete_clip_count']} / {catalog['clip_count']} 段；透明全帧人工复核 {catalog['transparent_reviewed_clip_count']} / {catalog['clip_count']} 段。",
    ]
    for filename, lines in (("素材命名索引.txt", names), ("兼用卡索引.txt", reuse), ("使用说明.txt", instructions)):
        (root / filename).write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True, help="Existing library root")
    parser.add_argument("--partial", action="store_true", help="Clearly label and allow an unfinished preview")
    args = parser.parse_args()
    root = args.out.resolve()
    catalog = merge_assets(root, args.partial)
    write_json(root / "索引" / "assets.json", catalog)
    encoded = json.dumps(catalog, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c").replace("&", "\\u0026")
    if (root / '校色样片/v4/index.html').is_file():
        sample_link = ' · <a href="校色样片/v4/index.html">局部边界矫正样片（待确认）</a>'
    elif (root / '校色样片/v3/index.html').is_file():
        sample_link = ' · <a href="校色样片/v3/index.html">连续边界与褶皱样片（待确认）</a>'
    elif (root / '校色样片/v2/index.html').is_file():
        sample_link = ' · <a href="校色样片/v2/index.html">四视图白裙修正版（待确认）</a>'
    else:
        sample_link = ' · <a href="校色样片/v1/index.html">四视图校色样片（待确认）</a>' if (root / '校色样片/v1/index.html').is_file() else ''
    page = HTML_TEMPLATE.replace("__ASSET_JSON__", encoded).replace('__COLOUR_SAMPLE_LINK__', sample_link)
    (root / "index.html").write_text(page, encoding="utf-8")
    write_text_indexes(root, catalog)
    print(f"Rendered {catalog['clip_count']} clips, {catalog['source_frame_count']} frames, mode={catalog['mode']}")
    print(root / "index.html")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
