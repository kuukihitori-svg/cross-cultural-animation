#!/usr/bin/env python3
"""Convert verified v5 native titles into observed Jianying 11.5 text schema.

Reads source archives' extracted metadata. Writes a merge fragment, mapping, and
audit; does not mutate any source draft or invent unobserved rich-text keys.
"""
from __future__ import annotations
import argparse
import copy
import hashlib
import json
from pathlib import Path
import uuid
import xml.etree.ElementTree as ET

FPS, W, H = 30, 1920, 1080
NS = uuid.UUID("ef4ce6cb-f0d2-4c77-a6dd-1c678714715f")
CALIBRATION_PX = 76
CALIBRATION_RICH_SIZE = 9
CALIBRATION_CLIP_SCALE = 0.75438924358774


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def uid(key):
    return str(uuid.uuid5(NS, key)).upper()


def frame_us(frame):
    return (int(frame) * 1_000_000 + FPS // 2) // FPS


def nodes(draft, path="root"):
    yield path, draft
    for i, entry in enumerate(draft.get("materials", {}).get("drafts", [])):
        child = entry.get("draft")
        if isinstance(child, dict):
            yield from nodes(child, f"{path}.materials.drafts[{i}].draft")


def original_texts(template):
    by_segment, track_template, max_render = {}, None, 0
    for path, draft in nodes(template):
        materials = {m["id"]: m for m in draft.get("materials", {}).get("texts", [])}
        for track in draft.get("tracks", []):
            for segment in track.get("segments", []):
                max_render = max(max_render, int(segment.get("render_index", 0)))
                if segment.get("material_id") in materials:
                    if track_template is None:
                        track_template = copy.deepcopy(track)
                        track_template["segments"] = []
                    sid = segment["id"]
                    if sid in by_segment:
                        raise ValueError(f"Repeated original segment ID: {sid}")
                    by_segment[sid] = {
                        "path": path, "segment": segment,
                        "material": materials[segment["material_id"]]
                    }
    if not by_segment or track_template is None:
        raise ValueError("No original native text schema found.")
    return by_segment, track_template, max_render


def props(node):
    return {p.get("name"): p.text for p in node.findall("property")}


def physical_items(title):
    root = ET.fromstring(title["native_title_xml"])
    out = []
    for i, item in enumerate(root.findall("item")):
        if item.get("type") != "QGraphicsTextItem":
            raise ValueError("Unexpected non-text native title item.")
        content, position = item.find("content"), item.find("position")
        transform = position.findtext("transform")
        if transform != "1,0,0,0,1,0,0,0,1":
            raise ValueError(f"Unbaked native title transform: {transform}")
        out.append({
            "index": i, "text": content.text or "",
            "x": float(position.get("x")), "y": float(position.get("y")),
            "box_width": float(content.get("box-width")),
            "box_height": float(content.get("box-height")),
            "font_px": float(content.get("font-pixel-size")),
            "font_family": content.get("font"),
            "font_weight": int(content.get("font-weight", "400")),
            "italic": content.get("font-italic", "0") != "0",
            "underline": content.get("font-underline", "0") != "0",
            "outline_px": float(content.get("font-outline", "0")),
            "native_xml_attributes": dict(content.attrib),
        })
    return out


def item_centers(group, all_items):
    indices = group["native_item_indices"]
    bbox = group["actual_native_glyph_bbox"]
    cx, cy = (bbox[0] + bbox[2]) / 2, (bbox[1] + bbox[3]) / 2
    if len(indices) == 1:
        return {indices[0]: (cx, cy)}, "measured_native_glyph_center"
    # The two verified multi-item Japanese captions use separately positioned,
    # same-size centered lines. Preserve relative line origins exactly, anchored
    # to their measured combined glyph center. No unverified Qt-to-CapCut text
    # bounding-box identity is claimed.
    items = [all_items[i] for i in indices]
    if len({i["font_px"] for i in items}) != 1:
        raise ValueError("Mixed-size multi-item group requires explicit mapping.")
    box_cx = (min(i["x"] for i in items) +
              max(i["x"] + i["box_width"] for i in items)) / 2
    origin_cy = (min(i["y"] for i in items) + max(i["y"] for i in items)) / 2
    centers = {i["index"]: (i["x"] + i["box_width"] / 2 + cx - box_cx,
                           i["y"] + cy - origin_cy) for i in items}
    return centers, "native_independent_line_origins_anchored_to_group_glyph_center"


def make_material(old, item, fill, font_path, mid, sid):
    m = copy.deepcopy(old)
    size = item["font_px"] * CALIBRATION_RICH_SIZE * CALIBRATION_CLIP_SCALE / CALIBRATION_PX
    value = 1.0 if fill == "white" else 0.0
    length_utf16 = len(item["text"].encode("utf-16-le")) // 2
    rich = {
        "text": item["text"],
        "styles": [{
            "fill": {"alpha": 1.0, "content": {
                "render_type": "solid", "solid": {"alpha": 1.0, "color": [value] * 3}}},
            "font": {"id": "", "path": font_path},
            "range": [0, length_utf16], "size": size
        }]
    }
    encoded = json.dumps(rich, ensure_ascii=False, separators=(",", ":"))
    changes = {
        "id": mid, "content": encoded, "base_content": encoded,
        "font_size": size, "font_path": font_path, "font_name": item["font_family"],
        "font_id": "", "font_resource_id": "", "font_url": "",
        "font_third_resource_id": "", "font_team_id": "",
        "font_title": "none", "font_source_platform": 0,
        "text_color": "#FFFFFF" if fill == "white" else "#000000",
        "text_alpha": 1, "global_alpha": 1,
        "border_color": "#000000" if fill == "white" else "#FFFFFF",
        "border_width": item["outline_px"] / item["font_px"],
        "border_alpha": 1, "border_mode": 0,
        "bold_width": 0, "underline": item["underline"],
        "italic_degree": 0, "has_shadow": False, "shadow_alpha": 0,
        "alignment": 1, "fixed_width": -1, "fixed_height": -1,
        "line_max_width": 1.0, "force_apply_line_max_width": False,
        "relevance_segment": [sid], "group_id": "", "lyric_group_id": "",
        "recognize_text": item["text"], "recognize_task_id": "",
        "recognize_model": "", "language": "", "translate_original_text": "",
        "words": {"start_time": [], "text": [], "end_time": []},
        "current_words": {"start_time": [], "text": [], "end_time": []},
        "subtitle_keywords": {"range": []}, "text_to_audio_ids": [],
    }
    # Optional recognition metadata differs between the observed ordinary-text
    # and subtitle materials. Clear it only when that field is actually present.
    m.update({key: value for key, value in changes.items() if key in old})
    if item["font_weight"] != 400 or item["italic"]:
        raise ValueError("Unexpected native font weight/italic style.")
    # All keys above are observed outer-material fields or observed rich fields.
    if not set(m).issubset(old):
        raise ValueError(f"Invented material keys: {set(m) - set(old)}")
    return m, size


def make_segment(old, start, end, center, mid, sid, render):
    s = copy.deepcopy(old)
    s.update({
        "id": sid, "material_id": mid,
        "target_timerange": {"start": frame_us(start), "duration": frame_us(end) - frame_us(start)},
        "render_timerange": {"start": 0, "duration": 0},
        "clip": {"rotation": 0, "transform": {
            "x": (center[0] - W / 2) / (W / 2),
            "y": (H / 2 - center[1]) / (H / 2)},
            "flip": {"horizontal": False, "vertical": False},
            "scale": {"x": 1.0, "y": 1.0}, "alpha": 1},
        "speed": 1, "reverse": False, "is_loop": False,
        "common_keyframes": [], "keyframe_refs": [], "extra_material_refs": [],
        "group_id": "", "raw_segment_id": "", "render_index": render,
    })
    if "source_timerange" in s:
        s["source_timerange"] = None
    return s


def convert(root, font_relative):
    source = root / "source-v5"
    title_path = source / "notes-v5/title_data.json"
    plan_path = source / "notes-v5/dynamic-plan.json"
    mlt_path = source / "1008_双语字幕_v5.kdenlive"
    templates = list((root / "source-original/Timelines").glob("*/template.json"))
    if len(templates) != 1:
        raise ValueError(f"Expected one observed template.json, found {templates}")
    template_path = templates[0]
    data, plan, template = load(title_path), load(plan_path), load(template_path)
    if data["native_duration_frames"] != 12703 or data["native_tracks"] != 26 or plan["fps"] != 30:
        raise ValueError("Unexpected source timeline/profile.")
    font_source = root / "added-media/1008-SourceHanSansCN.ttf"
    if not font_source.is_file():
        raise FileNotFoundError(font_source)
    old, track_template, max_render = original_texts(template)
    plans = {t["segment_id"]: t for t in plan["titles"]}
    xml = ET.parse(mlt_path)
    producers = {p.get("id"): p for p in xml.findall("producer")}
    materials, mapping, groups, native_items = [], [], [], 0
    for title_index, title in enumerate(data["titles"]):
        source_id = title["segment_id"]
        if source_id not in old or source_id not in plans:
            raise ValueError(f"Missing original/template match: {source_id}")
        before = old[source_id]
        items = physical_items(title)
        native_items += len(items)
        item_partition = sorted(i for g in title["language_groups"] for i in g["native_item_indices"])
        if item_partition != list(range(len(items))):
            raise ValueError("Native text items are not partitioned exactly once by language.")
        # Verify every producer variant really present in the saved MLT.
        for variant in title["palette_variants"]:
            saved = props(producers[variant["producer_id"]]).get("xmldata")
            if ET.tostring(ET.fromstring(saved)) != ET.tostring(ET.fromstring(variant["xmldata"])):
                raise ValueError("Saved MLT variant differs from verified title data.")
        planned = {g["language"]: g for g in plans[source_id]["language_groups"]}
        for group in title["language_groups"]:
            language = group["language"]
            pg = planned[language]
            centers, center_method = item_centers(group, items)
            intervals = pg["intervals"]
            cursor = title["global_start_frame"]
            expected, converted = {}, {}
            for interval in intervals:
                start, end, fill = interval["global_start_frame"], interval["global_end_frame_exclusive"], interval["fill"]
                if start != cursor or end <= start or fill not in ("black", "white"):
                    raise ValueError("Palette coverage is not consecutive half-open frames.")
                cursor = end
                expected.update({f: fill for f in range(start, end)})
                for item_index in group["native_item_indices"]:
                    item = items[item_index]
                    key = f"{source_id}:{language}:{item_index}:{start}:{end}:{fill}"
                    sid, mid = uid("segment:" + key), uid("material:" + key)
                    material, rich_size = make_material(
                        before["material"], item, fill, font_relative, mid, sid)
                    segment = make_segment(before["segment"], start, end, centers[item_index],
                                           mid, sid, max_render + 10000 + len(mapping))
                    materials.append(material)
                    mapping.append({
                        "source_title_index_one_based": title_index + 1,
                        "source_segment_id": source_id, "source_draft_path": before["path"],
                        "source_material_id": before["material"]["id"],
                        "group_id": group["group_id"], "language": language,
                        "native_item_index": item_index, "kind": title["kind"],
                        "cue": title["cue"], "layout_policy": title["layout_policy"],
                        "text": item["text"], "global_start_frame": start,
                        "global_end_frame_exclusive": end, "fill": fill,
                        "outline": "black" if fill == "white" else "white",
                        "outline_px": item["outline_px"], "native_font_px": item["font_px"],
                        "jianying_rich_font_size": rich_size,
                        "native_position_px": {"x": item["x"], "y": item["y"]},
                        "native_text_box_px": [item["box_width"], item["box_height"]],
                        "native_group_actual_glyph_bbox_px": group["actual_native_glyph_bbox"],
                        "mapped_center_px": list(centers[item_index]),
                        "position_mapping_method": center_method,
                        "new_segment_id": sid, "new_material_id": mid, "segment": segment,
                    })
                    converted.setdefault(item_index, {}).update({f: fill for f in range(start, end)})
            if cursor != title["global_end_frame_exclusive"]:
                raise ValueError("Language group lost final frames.")
            if any(v != expected for v in converted.values()):
                raise ValueError("Converted per-object frame/color states differ from plan.")
            groups.append({"group_id": group["group_id"], "language": language,
                           "color_intervals": len(intervals), "frame_count": len(expected),
                           "native_items": len(group["native_item_indices"]),
                           "framewise_color_coverage_exact": True})
    if len(old) != 173 or len(groups) != 343 or native_items != 345 or len(mapping) != 363:
        raise ValueError("Unexpected v5 text/group/item/color-segment count.")
    lanes, tracks = {}, []
    root_non_text_track_count = sum(t.get("type") != "text" for t in template.get("tracks", []))
    for language in ("ja", "zh"):
        language_lanes = []
        records = sorted((r for r in mapping if r["language"] == language),
                         key=lambda r: (r["global_start_frame"], r["global_end_frame_exclusive"],
                                        r["source_title_index_one_based"], r["native_item_index"]))
        for record in records:
            lane = next((i for i, end in enumerate(language_lanes)
                         if end <= record["global_start_frame"]), len(language_lanes))
            if lane == len(language_lanes):
                language_lanes.append(0)
                track = copy.deepcopy(track_template)
                track.update({"id": uid(f"track:{language}:{lane}"),
                              "name": f"v5 {'日文' if language == 'ja' else '中文'} · {lane+1}",
                              "is_default_name": False, "segments": []})
                tracks.append(track)
                lanes[(language, lane)] = track
            language_lanes[lane] = record["global_end_frame_exclusive"]
            track = lanes[(language, lane)]
            record["segment"]["track_render_index"] = root_non_text_track_count + tracks.index(track)
            track["segments"].append(record["segment"])
            record["new_track_id"] = track["id"]
    exported_mapping = [{k: v for k, v in r.items() if k != "segment"} for r in mapping]
    hashes = {"title_data": digest(title_path), "dynamic_plan": digest(plan_path),
              "saved_v5_mlt": digest(mlt_path), "observed_jianying_template": digest(template_path),
              "font": digest(font_source)}
    caps = [
        "Frame intervals, language text objects, fill colors and opposite-outline color changes are verified against v5 native data.",
        "Jianying text center coordinates are derived from normalized canvas transform fields observed in the original template; no nested transform is reapplied.",
        "Font-size inverse uses the original measured Jianying-to-Kdenlive sample calibration. Cross-engine font rasterization, glyph bearings, line-height and outline thickness are not verified in Jianying 11.5.",
        "The two separately positioned Japanese caption lines remain separate editable text materials; their relative native line origins are retained. One source row includes a preserved trailing newline.",
        "No native JiaYing GUI import/render check is claimed.",
    ]
    output = {
        "format": "jianying_v5_native_text_merge_fragment", "fps": FPS,
        "canvas_config": {"width": W, "height": H, "ratio": "original"},
        "duration_frames": 12703, "duration_us": frame_us(12703),
        "font_relative_path": font_relative, "source_hashes": hashes,
        "expected_root_non_text_track_count": root_non_text_track_count,
        "materials_texts": materials, "tracks": tracks,
        "mapping": exported_mapping, "language_groups": groups,
        "old_text_removal": {
            "recursive": True,
            "source_segment_ids": sorted(old),
            "source_material_ids": sorted(v["material"]["id"] for v in old.values()),
            "strategy": "For root and every materials.drafts[].draft: collect materials.texts IDs; remove text tracks/segments referencing those IDs; set materials.texts=[]; drop empty text tracks. Preserve every non-text segment, nested draft, curve/effect and material category. Then append this fragment ONLY to the top-level root.",
            "orphan_text_animation_materials": "May be left unused; do not globally delete curves or animations needed by non-text segments."
        },
        "capabilities_and_limits": caps,
    }
    audit = {
        "passed": True, "source_hashes": hashes,
        "source_title_count": 173, "language_group_count": 343,
        "language_group_counts": {"ja": 171, "zh": 172},
        "native_text_object_count": native_items,
        "logical_language_color_intervals": sum(g["color_intervals"] for g in groups),
        "editable_text_materials": len(materials), "editable_text_segments": len(mapping),
        "text_tracks": len(tracks),
        "groups_all_frame_color_states_exact": all(g["framewise_color_coverage_exact"] for g in groups),
        "group_frame_total": sum(g["frame_count"] for g in groups),
        "physical_text_object_frame_total": sum(g["frame_count"] * g["native_items"] for g in groups),
        "palette_switch_count": len(plan["switches"]),
        "interval_semantics": "[start_frame,end_frame_exclusive); target microseconds use rounded shared boundary, duration=end_us-start_us",
        "decision_frame_not_used": True, "font_relative_path": font_relative,
        "font_source_exists": True, "font_sha256": hashes["font"],
        "font_pixel_to_rich_size_factor": CALIBRATION_RICH_SIZE * CALIBRATION_CLIP_SCALE / CALIBRATION_PX,
        "pixel_center_to_normalized_transform": {"x": "(cx-960)/960", "y": "(540-cy)/540"},
        "legacy_recognition_karaoke_timing_removed": True,
        "parent_transform_reapplied": False,
        "all_345_source_text_objects_preserved_character_for_character": True,
        "new_material_keys_outside_observed_template": [],
        "old_text_segment_ids_to_remove_count": len(old),
        "source_files_modified": False, "Jianying_GUI_import_verified": False,
        "caps": caps,
        "before_after_examples": exported_mapping[:4] +
            [r for r in exported_mapping if "拉拉·蕾" in r["text"]][:1],
    }
    root.mkdir(parents=True, exist_ok=True)
    (root / "verification").mkdir(exist_ok=True)
    (root / "converted-text.json").write_text(json.dumps(output, ensure_ascii=False, indent=2) + "\n")
    audit["converted_text_sha256"] = digest(root / "converted-text.json")
    (root / "verification/v5-text-conversion-audit.json").write_text(
        json.dumps(audit, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps({k: audit[k] for k in [
        "passed", "editable_text_materials", "editable_text_segments", "text_tracks",
        "logical_language_color_intervals", "group_frame_total", "font_sha256"
    ]}, ensure_ascii=False))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--font-relative", default="materials/fonts/1008-SourceHanSansCN.ttf")
    args = parser.parse_args()
    convert(args.root.resolve(), args.font_relative)


if __name__ == "__main__":
    main()

