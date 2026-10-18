"""Invalidate only four known original compound render caches.

Eight other compound video materials in the observed source already have an
empty path and resolve through extra_material_refs to embedded draft objects.
This applies that observed representation to four known cached compounds;
Jianying-client import/render behavior still needs native-client validation.
"""
from __future__ import annotations

import json


TARGETS = {
    "6684491F-D9ED-4809-BC9A-95E6A08DBC50": (
        "Resources/combination/B0A89A5B-6F4B-4b65-AA90-653FEA269BDE_video.mp4",
        "AC23CDB7-CCE0-4ae6-82AD-0AE7282B4E8C",
    ),
    "AC96E426-CE49-4f06-88E6-021A83279775": (
        "Resources/combination/2BFA7B70-D144-46ea-B37D-F78EDBA9F73F_audio.aac",
        "B064DDDF-6FD1-4f61-9285-F10F6A2007F4",
    ),
    "2D50BD42-2864-4b59-A850-4311AB8DA2C7": (
        "Resources/combination/CE08BCA7-25A4-4278-928A-3E639EAB2A47_video.mp4",
        "94141E31-AE41-4044-A100-76A6AA2B1CF7",
    ),
    "69C7CAB0-8C5E-48c2-B7F1-7DF053DA3D7B": (
        "Resources/combination/91841876-50B7-46a4-9C3D-B5AB15D35E56_video.mp4",
        "72069AB4-3DB5-4bf3-AFEF-BFBF245B4CAC",
    ),
}


def _walk(draft, path="main"):
    yield draft, path
    for i, material in enumerate(draft.get("materials", {}).get("drafts", [])):
        child = material.get("draft")
        if isinstance(child, dict):
            yield from _walk(child, f"{path}/materials/drafts/{i}/draft")


def invalidate_compound_caches(draft):
    """Mutate only cached paths/flags; preserve source and nested-draft links."""
    drafts = {}
    draft_paths = {}
    materials = {}
    segments = {}
    for child, path in _walk(draft):
        for i, item in enumerate(child.get("materials", {}).get("drafts", [])):
            drafts[item["id"]] = item
            draft_paths[item["id"]] = f"{path}/materials/drafts/{i}"
        for category in ("videos", "audios"):
            for i, item in enumerate(child.get("materials", {}).get(category, [])):
                if item.get("id") in TARGETS:
                    if item["id"] in materials:
                        raise ValueError("Duplicate target compound material")
                    materials[item["id"]] = (item, f"{path}/materials/{category}/{i}")
        for ti, track in enumerate(child.get("tracks", [])):
            for si, item in enumerate(track.get("segments", [])):
                if item.get("material_id") in TARGETS:
                    segments.setdefault(item["material_id"], []).append(
                        (item, f"{path}/tracks/{ti}/segments/{si}")
                    )
    if set(materials) != set(TARGETS):
        raise ValueError("Expected exactly the four known compound material IDs")

    # Validate the complete dependency graph before making any mutations.
    for mid, (expected_path, did) in TARGETS.items():
        material, _ = materials[mid]
        if material.get("path") not in (expected_path, ""):
            raise ValueError(f"Unexpected cache path for {mid}")
        nested = drafts.get(did)
        if not nested or nested.get("type") != "combination" or not isinstance(nested.get("draft"), dict):
            raise ValueError(f"Missing embedded combination draft {did}")
        uses = segments.get(mid, [])
        if not uses or any(did not in s.get("extra_material_refs", []) for s, _ in uses):
            raise ValueError(f"Compound segment lacks the verified draft reference: {mid}")
        stem = expected_path.rsplit("/", 1)[1].rsplit("_", 1)[0]
        if nested.get("combination_id") != stem:
            raise ValueError("Cache filename/combination identity mismatch")

    records = []
    for mid, (expected_path, did) in TARGETS.items():
        material, material_path = materials[mid]
        nested = drafts[did]
        dependencies_before = [json.dumps(s.get("extra_material_refs", [])) for s, _ in segments[mid]]
        record = {
            "material_id": mid,
            "material_native_path": material_path,
            "cache_path_before": material.get("path"),
            "original_cache_path": expected_path,
            "draft_material_id": did,
            "draft_native_path": draft_paths[did],
            "draft_file_path_preserved": nested.get("draft_file_path"),
            "combination_id_preserved": nested.get("combination_id"),
            "segment_ids": [s["id"] for s, _ in segments[mid]],
            "segment_native_paths": [p for _, p in segments[mid]],
            "precompile_combination_before": nested.get("precompile_combination"),
            "draft_cover_path_before": nested.get("draft_cover_path"),
        }
        material["path"] = ""
        # These fields are empty in the source. Clear an alias only when it
        # repeats this exact known cache; never erase another media resource.
        for key in ("media_path", "reverse_path", "intensifies_path", "reverse_intensifies_path"):
            if material.get(key) == expected_path:
                material[key] = ""
        algorithm = material.get("video_algorithm")
        if isinstance(algorithm, dict) and algorithm.get("path") == expected_path:
            algorithm["path"] = ""
        nested["precompile_combination"] = False
        if "draft_cover_path" in nested:
            nested["draft_cover_path"] = ""
        assert dependencies_before == [json.dumps(s.get("extra_material_refs", [])) for s, _ in segments[mid]]
        record.update({"cache_path_after": "", "precompile_combination_after": False,
                       "embedded_draft_and_extra_material_refs_preserved": True})
        records.append(record)
    return {
        "invalidated_compound_count": len(records),
        "records": records,
        "ordinary_media_paths_modified": 0,
        "cover_only_media_left_unchanged": "Resources/cover/D7955C4D-162E-450a-827A-808A12B5DC89.jpg",
        "native_client_regeneration_verified": False,
    }
