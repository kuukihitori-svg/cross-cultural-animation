#!/usr/bin/env python3
"""Catalog actual retained sub-01 Chisco trials from official source evidence.

The FIFF/EDF reader is reused from the validated 2026-10-14 extraction script.
Only original XLSX A cells verified against retained official Word metadata are
cataloged. textmaps indices are never interpreted as trial indices. Sparse FIF
structure and EDF headers establish source locations, not EEG sample extraction.
native_trigger_verified remains false until extraction checks actual triggers.
Use --fetch for bounded acquisition; every request is limited to 15 seconds and
at most two attempts. Interrupted runs are resumable from verified byte caches.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import shutil
from collections import Counter
from datetime import datetime, timezone
import re
import signal
import struct
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

import numpy as np
import openpyxl

ROOT = Path(__file__).resolve().parents[1]
SOURCE_REPO = "OpenNeuroDatasets/ds005170"
SOURCE_REF = "1.0.1"
S3_PREFIX = "https://s3.amazonaws.com/openneuro.org/ds005170/"
CHANNELS = ("Fz", "Cz", "C3", "C4")
TRIGGER_VALUE = 65380
TRIGGER_BASE = 65280
NATIVE_HZ = 1000
OFFICIAL_HZ = 500
IMAGERY_DELAY_S = 5
WINDOW_S = 3

# FIFF standard tag identifiers. Any structural uncertainty is an error.
FIFF_FILE_ID = 100
FIFF_BLOCK_START = 104
FIFF_BLOCK_END = 105
FIFF_SFREQ = 201
FIFF_DESCRIPTION = 206
FIFF_FIRST_SAMPLE = 208
FIFF_LAST_SAMPLE = 209
FIFF_MNE_EVENT_LIST = 3561
FIFF_MNE_EPOCHS_SELECTION = 3800
FIFFB_MNE_METADATA = 3811
FIFFT_INT = 3
FIFFT_FLOAT = 4
FIFFT_DOUBLE = 5
FIFFT_STRING = 10


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def write_json(path: Path, value) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n")
    temporary.replace(path)


class SourceError(RuntimeError):
    pass


class RequestDeadline:
    """Linux wall-clock deadline, including connect, redirects and body read."""

    def __init__(self, seconds):
        self.seconds = seconds

    def __enter__(self):
        self.previous = signal.getsignal(signal.SIGALRM)
        if signal.getitimer(signal.ITIMER_REAL)[0]:
            raise SourceError("Cannot replace an existing process alarm")
        def expire(signum, frame):
            raise TimeoutError(f"Whole HTTP request exceeded {self.seconds} seconds")
        signal.signal(signal.SIGALRM, expire)
        signal.setitimer(signal.ITIMER_REAL, self.seconds)

    def __exit__(self, *args):
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, self.previous)


class Acquisition:
    """Bounded HTTP reads, verified Range responses, auditable byte cache.

    urllib inherits proxy and CA environment settings. TLS verification remains
    enabled. This catalog adds at most one retry; there is no permission escalation.
    --offline-cache allows replay of already acquired bytes without HTTP.
    """

    def __init__(self, cache: Path, offline: bool = False, timeout: float = 15):
        self.cache, self.offline, self.timeout = cache, offline, timeout
        cache.mkdir(parents=True, exist_ok=True)
        self.manifest = []

    def get(self, url: str, start=None, end=None, max_bytes=8_000_000) -> bytes:
        ranged = start is not None
        if ranged and (end is None or start < 0 or end < start):
            raise SourceError("Invalid requested byte range")
        key = digest(f"{url}|{start}|{end}".encode())
        path = self.cache / f"{key}.bin"
        meta_path = self.cache / f"{key}.json"
        if path.exists() and meta_path.exists():
            meta = json.loads(meta_path.read_text())
            data = path.read_bytes()
            if digest(data) != meta["sha256"]:
                raise SourceError(f"Corrupt local cache {path}")
            self.manifest.append(meta)
            return data
        if self.offline:
            raise SourceError(f"Offline cache missing: {url} bytes {start}-{end}")
        headers = {"Accept-Encoding": "identity", "User-Agent": "Chisco-evidence-extraction/1.0"}
        if ranged:
            headers["Range"] = f"bytes={start}-{end}"
            expected = end - start + 1
            if expected > max_bytes:
                raise SourceError("Requested range exceeds byte budget")
        began = time.monotonic()
        with RequestDeadline(self.timeout), urllib.request.urlopen(urllib.request.Request(url, headers=headers),
                                    timeout=self.timeout) as response:
            status = response.status
            content_range = response.headers.get("Content-Range")
            total = None
            if ranged:
                match = re.fullmatch(r"bytes (\d+)-(\d+)/(\d+)", content_range or "")
                if status != 206 or not match or tuple(map(int, match.groups()[:2])) != (start, end):
                    raise SourceError(f"Server did not return exact requested Range: {status} {content_range}")
                total = int(match[3])
                if end >= total:
                    raise SourceError("Range exceeds server-advertised file size")
            elif status != 200:
                raise SourceError(f"Unexpected full-file response status {status}")
            content_length = response.headers.get("Content-Length")
            if content_length and int(content_length) > max_bytes:
                raise SourceError("Server response exceeds byte budget")
            data = response.read((expected if ranged else max_bytes) + 1)
            if time.monotonic() - began > self.timeout:
                raise SourceError("Response exceeded request time budget")
            if len(data) > max_bytes or (ranged and len(data) != expected):
                raise SourceError("Response byte count differs from expected")
            if content_length and len(data) != int(content_length):
                raise SourceError("Incomplete HTTP response")
            meta = {"url": url, "byte_start": start, "byte_end_inclusive": end,
                    "response_status": status, "content_range": content_range,
                    "source_size_advertised": total, "etag": response.headers.get("ETag"),
                    "last_modified": response.headers.get("Last-Modified"),
                    "bytes": len(data), "sha256": digest(data), "cache_file": path.name,
                    "whole_source_hash_verified": not ranged}
        path.write_bytes(data)
        write_json(meta_path, meta)
        self.manifest.append(meta)
        return data


def source_url(path: str) -> str:
    return S3_PREFIX + urllib.parse.quote(path, safe="/")


def get_source_tree(acq: Acquisition, evidence: Path) -> dict:
    url = f"https://api.github.com/repos/{SOURCE_REPO}/git/trees/{SOURCE_REF}?recursive=1"
    data = acq.get(url, max_bytes=12_000_000)
    tree = json.loads(data)
    if tree.get("truncated"):
        raise SourceError("Source Git tree is truncated; cannot reliably resolve names")
    if not tree.get("sha") or not isinstance(tree.get("tree"), list):
        raise SourceError("Unexpected source Git tree response")
    (evidence / "source-tree.json").write_bytes(data)
    return tree


def extract_run(path: str) -> int:
    match = re.search(r"(?:^|_)run-(\d+)_eeg\.(?:edf|fif)$", path)
    if not match:
        raise SourceError(f"Unrecognized actual run filename: {path}")
    return int(match[1])


def annex_identity(acq: Acquisition, node: dict) -> dict:
    """Record immutable Git blob pointer, without claiming partial-source hash."""
    url = f"https://raw.githubusercontent.com/{SOURCE_REPO}/{SOURCE_REF}/" + urllib.parse.quote(node["path"], safe="/")
    pointer = acq.get(url, max_bytes=500_000)
    # annex symlinks are short UTF-8 text. A real large file must not be fetched.
    try:
        text = pointer.decode().strip()
    except UnicodeDecodeError as exc:
        raise SourceError("Expected Git annex pointer, obtained binary content") from exc
    match = re.search(r"(SHA256E|SHA256|MD5E|MD5)-s(\d+)--([0-9a-fA-F]{32,64})(?:\.[^/]*)?$", text)
    if not match:
        raise SourceError(f"Unrecognized source annex pointer for {node['path']}")
    return {"path": node["path"], "snapshot_ref": SOURCE_REF,
            "git_blob_sha1": node["sha"], "pointer_text": text,
            "algorithm": match[1].replace("E", ""), "source_size": int(match[2]),
            "source_digest_from_pointer": match[3].lower(),
            "source_digest_independently_verified": False}


class RemoteFile:
    """Sparse aligned cache for FIFF structure; never read the epoch data matrix."""

    def __init__(self, acq: Acquisition, url: str, size: int, block_size=65536):
        self.acq, self.url, self.size = acq, url, size
        self.block_size = block_size
        self.blocks = {}

    def read(self, start: int, length: int) -> bytes:
        if length < 0 or start < 0 or start + length > self.size:
            raise SourceError("Sparse source read out of bounds")
        pieces = []
        while length:
            block = start // self.block_size
            begin = block * self.block_size
            if block not in self.blocks:
                end = min(begin + self.block_size, self.size) - 1
                self.blocks[block] = self.acq.get(self.url, begin, end)
            offset = start - begin
            n = min(length, len(self.blocks[block]) - offset)
            pieces.append(self.blocks[block][offset:offset + n])
            start += n
            length -= n
        return b"".join(pieces)


class CoveredRange:
    """Read channel subranges from one actual, verified EDF record excerpt."""

    def __init__(self, base, url, start, data):
        self.base, self.url, self.start, self.data = base, url, start, data

    def get(self, url, start=None, end=None, **kwargs):
        if url == self.url and start is not None and end is not None:
            if self.start <= start <= end < self.start + len(self.data):
                return self.data[start - self.start:end - self.start + 1]
        return self.base.get(url, start, end, **kwargs)


def metadata_records(payload: bytes):
    value = json.loads(payload.decode("utf-8").rstrip("\x00"))
    if isinstance(value, list) and all(isinstance(x, dict) for x in value):
        return value
    if isinstance(value, dict) and "columns" in value and "data" in value:
        return [dict(zip(value["columns"], row)) for row in value["data"]]
    raise SourceError("Unknown official metadata JSON representation")


def parse_fif(acq: Acquisition, path: str, identity: dict, evidence: Path) -> dict:
    rf = RemoteFile(acq, source_url(path), identity["source_size"])
    pos, blocks, tags, seen = 0, [], [], set()
    wanted = {FIFF_SFREQ, FIFF_FIRST_SAMPLE, FIFF_LAST_SAMPLE,
              FIFF_MNE_EVENT_LIST, FIFF_MNE_EPOCHS_SELECTION, FIFF_DESCRIPTION}
    values = {}
    for _ in range(5000):
        if pos in seen:
            raise SourceError("Cycle in FIFF next-tag pointer")
        seen.add(pos)
        kind, dtype, size, nxt = struct.unpack(">iiii", rf.read(pos, 16))
        if not tags and kind != FIFF_FILE_ID:
            raise SourceError("Source is not an uncompressed standard FIFF file")
        if size < 0 or pos + 16 + size > rf.size:
            raise SourceError("Invalid FIFF tag size")
        entry = {"offset": pos, "kind": kind, "type": dtype, "bytes": size,
                 "next": nxt, "block_stack": list(blocks)}
        payload = None
        if kind in wanted or kind in (FIFF_BLOCK_START, FIFF_BLOCK_END):
            if size > 4_000_000:
                raise SourceError("Metadata FIFF tag exceeds byte budget")
            payload = rf.read(pos + 16, size)
            fname = f"fif-tag-{pos}-{kind}.bin"
            (evidence / fname).write_bytes(payload)
            entry.update({"payload_file": fname, "sha256": digest(payload)})
        if kind == FIFF_BLOCK_START:
            if dtype != FIFFT_INT or size != 4:
                raise SourceError("Invalid FIFF block start")
            blocks.append(struct.unpack(">i", payload)[0])
        elif kind == FIFF_BLOCK_END:
            block = struct.unpack(">i", payload)[0]
            if not blocks or blocks.pop() != block:
                raise SourceError("Unbalanced FIFF blocks")
        elif kind in wanted:
            values.setdefault(kind, []).append((entry, payload))
        tags.append(entry)
        if nxt == -1:
            break
        pos = nxt if nxt > 0 else pos + 16 + size
    else:
        raise SourceError("FIFF tag count exceeds bound")
    write_json(evidence / "fif-tag-index.json", tags)
    for kind in (FIFF_MNE_EVENT_LIST, FIFF_MNE_EPOCHS_SELECTION):
        if len(values.get(kind, [])) != 1:
            raise SourceError(f"Expected one official FIFF tag {kind}")
    selection_entry, selection_bytes = values[FIFF_MNE_EPOCHS_SELECTION][0]
    if selection_entry["type"] != FIFFT_INT or len(selection_bytes) % 4:
        raise SourceError("Unexpected FIFF epoch-selection encoding")
    selection = np.frombuffer(selection_bytes, dtype=">i4").astype(np.int64)
    if len(selection) == 0 or np.any(selection < 0) or np.any(np.diff(selection) <= 0):
        raise SourceError("Official retained selection must be strictly increasing")
    # Standard MNE epoch metadata is FIFF_DESCRIPTION (206) nested inside
    # FIFFB_MNE_METADATA (3811), not a tag whose kind is 3811. Other description
    # tags store event names/annotations and must not be accepted as metadata.
    descriptions = [(entry, payload) for entry, payload in values.get(FIFF_DESCRIPTION, [])
                    if entry["block_stack"] and entry["block_stack"][-1] == FIFFB_MNE_METADATA]
    if len(descriptions) != 1:
        raise SourceError("Expected one FIFF_DESCRIPTION inside official metadata block 3811")
    metadata_entry, metadata_bytes = descriptions[0]
    if metadata_entry["type"] != FIFFT_STRING:
        raise SourceError("Unexpected official metadata FIFF encoding")
    records = metadata_records(metadata_bytes)
    if len(records) != len(selection):
        raise SourceError("Official metadata and retained selection length mismatch")
    events_entry, event_bytes = values[FIFF_MNE_EVENT_LIST][0]
    if events_entry["type"] != FIFFT_INT or len(event_bytes) != len(selection) * 3 * 4:
        raise SourceError("Unexpected official epoch-events FIFF encoding")
    # Support the two documented vector layout variants and resolve by event codes.
    ints = np.frombuffer(event_bytes, dtype=">i4").astype(np.int64)
    layouts = [ints.reshape(-1, 3), ints.reshape(3, -1).T]
    plausible = [x for x in layouts if np.all(x[:, 2] == TRIGGER_VALUE)
                 and np.all(x[:, 0] >= 0) and np.all(np.diff(x[:, 0]) > 0)]
    if len(plausible) != 1 and not (len(plausible) == 2 and np.array_equal(*plausible)):
        raise SourceError("Cannot uniquely establish official epoch-events orientation")
    events = plausible[0]
    sfreqs = []
    for entry, data in values.get(FIFF_SFREQ, []):
        typ = {FIFFT_FLOAT: ">f4", FIFFT_DOUBLE: ">f8"}.get(entry["type"])
        if typ:
            sfreqs.extend(np.frombuffer(data, dtype=typ).tolist())
    if not sfreqs or any(abs(x - OFFICIAL_HZ) > 1e-8 for x in sfreqs):
        raise SourceError("Official FIF sampling frequency differs from expected 500 Hz")
    sample_tags = {}
    for kind in (FIFF_FIRST_SAMPLE, FIFF_LAST_SAMPLE):
        vals = [(entry, struct.unpack(">i", data)[0]) for entry, data in values.get(kind, [])
                if entry["type"] == FIFFT_INT and len(data) == 4]
        sample_tags[kind] = vals
    epoch_stack = selection_entry["block_stack"]
    def in_epoch(entry):
        stack = entry["block_stack"]
        return stack == epoch_stack or stack == epoch_stack[:len(stack)] and len(stack) > 1
    first = [v for e, v in sample_tags[FIFF_FIRST_SAMPLE] if in_epoch(e)]
    last = [v for e, v in sample_tags[FIFF_LAST_SAMPLE] if in_epoch(e)]
    if first != [2500] or last != [4150]:
        raise SourceError(f"Unexpected official imagery epoch bounds: {first}, {last}; require [5,8.3] s")
    resolved = {"sampling_hz": OFFICIAL_HZ, "first_sample": first[0],
                "last_sample": last[0], "selection_zero_based": selection.tolist(),
                "events": events.tolist(), "metadata": records,
                "source_identity": identity, "epoch_event_layout_checked": True}
    write_json(evidence / "official-fif-metadata-selection-events.json", resolved)
    return resolved


def read_stimuli(data: bytes, evidence: Path, identity: dict) -> list:
    """Retain exact Excel A cells, including header; no punctuation conversion."""
    (evidence / "stimuli.xlsx").write_bytes(data)
    if len(data) != identity["source_size"]:
        raise SourceError("Stimulus workbook size differs from snapshot annex pointer")
    algorithm = identity["algorithm"].lower()
    if hashlib.new(algorithm, data).hexdigest() != identity["source_digest_from_pointer"]:
        raise SourceError("Stimulus workbook digest differs from snapshot annex pointer")
    identity["source_digest_independently_verified"] = True
    wb = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    if len(wb.sheetnames) != 1:
        raise SourceError("Expected one stimulus worksheet; do not guess a sheet")
    sheet = wb[wb.sheetnames[0]]
    rows = [list(row) for row in sheet.iter_rows(values_only=True)]
    write_json(evidence / "stimuli-actual-cells.json", {
        "sheet": sheet.title, "rows": rows, "source_identity": identity,
        "excel_row_numbers_one_based": True})
    return rows


def verify_stimulus_mapping(rows: list, fif: dict) -> dict:
    """Prove A[trial+2] equals all retained official labels, then choose text col."""
    selection, records = fif["selection_zero_based"], fif["metadata"]
    if max(selection) + 2 > len(rows):
        raise SourceError("Official selection exceeds original Excel stimulus rows")
    expected = [rows[trial + 1][0] for trial in selection]
    if not all(isinstance(text, str) for text in expected):
        raise SourceError("Original stimulus A cells are not exact strings")
    common = set.intersection(*(set(record) for record in records))
    matching_columns = [key for key in common
                        if [record[key] for record in records] == expected]
    if len(matching_columns) != 1:
        raise SourceError("Cannot uniquely verify all retained metadata labels against original Excel A")
    return {"metadata_text_column": matching_columns[0],
            "excel_header_rows": 1, "excel_stimulus_column": "A",
            "all_retained_rows_checked": len(records), "all_retained_rows_match": True,
            "mapping": [{"retained_epoch_zero": i, "original_trial_zero": trial,
                         "excel_row_one_based": trial + 2, "text": text,
                         "official_event": fif["events"][i]}
                        for i, (trial, text) in enumerate(zip(selection, expected))]}


def parse_edf_header(raw: bytes) -> dict:
    if len(raw) < 256 or raw[:8].strip() != b"0":
        raise SourceError("Expected EDF 16-bit header, not BDF or unknown format")
    def number(start, end, cast=int):
        return cast(raw[start:end].decode("ascii").strip())
    n = number(252, 256)
    size = number(184, 192)
    if n < 1 or n > 512 or size != 256 + 256 * n or len(raw) != size:
        raise SourceError("Unexpected EDF signal/header count")
    records = number(236, 244)
    duration = number(244, 252, float)
    if records <= 0 or duration <= 0:
        raise SourceError("EDF must have known positive recording length")
    pos, fields = 256, {}
    for name, width in [("label",16),("transducer",80),("unit",8),
                        ("physical_min",8),("physical_max",8),("digital_min",8),
                        ("digital_max",8),("prefilter",80),("samples_per_record",8),
                        ("reserved",32)]:
        fields[name] = [raw[pos + i*width:pos + (i+1)*width].decode("ascii").strip()
                        for i in range(n)]
        pos += n * width
    signals, offset = [], 0
    for i in range(n):
        signal = {name: values[i] for name, values in fields.items()}
        for name in ("physical_min", "physical_max"):
            signal[name] = float(signal[name])
        for name in ("digital_min", "digital_max", "samples_per_record"):
            signal[name] = int(signal[name])
        signal.update({"index_zero": i, "byte_offset_in_record": offset,
                       "sampling_hz": signal["samples_per_record"] / duration})
        if signal["samples_per_record"] <= 0:
            raise SourceError("EDF signal has no samples")
        signals.append(signal)
        offset += 2 * signal["samples_per_record"]
    return {"header_bytes": size, "records": records, "record_duration_s": duration,
            "bytes_per_record": offset, "signals": signals,
            "header_sha256": digest(raw), "reserved": raw[192:236].decode("ascii").strip()}


def read_edf_header(acq: Acquisition, path: str, identity: dict, evidence: Path):
    url = source_url(path)
    fixed = acq.get(url, 0, 255)
    size = int(fixed[184:192])
    raw = acq.get(url, 0, size - 1, max_bytes=200_000)
    header = parse_edf_header(raw)
    if header["reserved"].startswith("EDF+D"):
        raise SourceError("Discontinuous EDF+D cannot be indexed as continuous native samples")
    if size + header["records"] * header["bytes_per_record"] != identity["source_size"]:
        raise SourceError("EDF header length differs from snapshot annex file size")
    (evidence / "edf-header.bin").write_bytes(raw)
    write_json(evidence / "edf-header.json", header)
    return header


class CatalogAcquisition(Acquisition):
    def get(self, *args, **kwargs):
        for attempt in range(2):
            try:
                return super().get(*args, **kwargs)
            except (TimeoutError, OSError) as exc:
                if self.offline or attempt == 1:
                    raise
                print(f"Bounded HTTP retry: {type(exc).__name__}", flush=True)


def seed_prior_evidence(prior: Path, evidence: Path):
    """Copy immutable prior source evidence; no old extraction file is edited."""
    if not prior.exists():
        return
    evidence.mkdir(parents=True, exist_ok=True)
    for filename in ("source-tree.json",):
        dest = evidence / filename
        if not dest.exists():
            shutil.copy2(prior / filename, dest)
    for old_run in prior.glob("run-*"):
        new_run = evidence / old_run.name
        new_run.mkdir(exist_ok=True)
        for source in old_run.iterdir():
            if source.is_file() and not (new_run / source.name).exists():
                shutil.copy2(source, new_run / source.name)
    cache = evidence / "http-cache"
    cache.mkdir(exist_ok=True)
    for source in (prior / "http-cache").glob("*"):
        if source.is_file() and not (cache / source.name).exists():
            shutil.copy2(source, cache / source.name)


def run_nodes(nodes, run):
    edfs = [n for n in nodes if n["path"].startswith("sub-01/")
            and "_task-imagine_" in n["path"] and n["path"].endswith("_eeg.edf")
            and extract_run(n["path"]) == run]
    fifs = [n for n in nodes if n["path"].startswith("derivatives/preprocessed_fif/sub-01/")
            and "_task-imagine_" in n["path"] and n["path"].endswith("_eeg.fif")
            and extract_run(n["path"]) == run]
    xlsx = [n for n in nodes if n["path"] == f"textdataset/split_data_{run}.xlsx"]
    if len(edfs) != 1 or len(fifs) != 1 or len(xlsx) != 1:
        raise SourceError(f"Run {run}: cannot uniquely resolve actual EDF, FIF, XLSX")
    return edfs[0], fifs[0], xlsx[0]


def catalog_one_run(acq, nodes, run, evidence):
    run_evidence = evidence / f"run-{run}"
    run_evidence.mkdir(exist_ok=True)
    edf_node, fif_node, stimulus_node = run_nodes(nodes, run)
    edf_identity = annex_identity(acq, edf_node)
    fif_identity = annex_identity(acq, fif_node)
    stimulus_identity = annex_identity(acq, stimulus_node)
    write_json(run_evidence / "edf-source-identity.json", edf_identity)
    write_json(run_evidence / "fif-source-identity.json", fif_identity)
    xlsx = run_evidence / "stimuli.xlsx"
    raw = xlsx.read_bytes() if xlsx.exists() else acq.get(source_url(stimulus_node["path"]), max_bytes=2_000_000)
    rows = read_stimuli(raw, run_evidence, stimulus_identity)
    fif = parse_fif(acq, fif_node["path"], fif_identity, run_evidence)
    mapping = verify_stimulus_mapping(rows, fif)
    write_json(run_evidence / "all-retained-stimulus-mapping.json", mapping)
    header = read_edf_header(acq, edf_node["path"], edf_identity, run_evidence)
    for name in ("Fz", "Cz", "C3", "C4", "Trigger"):
        matches = [s for s in header["signals"] if s["label"] == name]
        if len(matches) != 1 or matches[0]["sampling_hz"] != NATIVE_HZ:
            raise SourceError(f"Run {run}: native channel {name} ambiguous or not 1000 Hz")
    all_original = set(range(len(rows) - 1))
    retained = set(fif["selection_zero_based"])
    rejected = sorted(all_original - retained)
    run_id = edf_node["path"].split("/")[-1].removesuffix("_eeg.edf")
    trials = []
    for entry in mapping["mapping"]:
        original = entry["original_trial_zero"]
        event = entry["official_event"]
        predicted_native = event[0] * (NATIVE_HZ // OFFICIAL_HZ)
        if predicted_native + 8 * NATIVE_HZ > header["records"] * header["record_duration_s"] * NATIVE_HZ:
            raise SourceError("Predicted imagery window exceeds recording extent")
        trials.append({
            "trial_id": f"chisco-sub01-run{run:02d}-trial{original:04d}",
            "dataset": "ds005170", "snapshot_ref": SOURCE_REF,
            "language": "zh", "participant_id": "sub-01",
            "recording_id": run_id, "run": run, "task": "imagine",
            "condition": "sentence imagined speech",
            "text": entry["text"], "sentence_category": rows[original + 1][1] if len(rows[original + 1]) > 1 else None,
            "retained_epoch_zero": entry["retained_epoch_zero"],
            "original_trial_zero": original, "trial_index": original,
            "excel_row_one_based": entry["excel_row_one_based"],
            "metadata_text_column": mapping["metadata_text_column"],
            "source_file": edf_node["path"], "eeg_file": edf_node["path"],
            "official_fif_file": fif_node["path"],
            "source_url": source_url(edf_node["path"]),
            "official_event": event, "official_sample_rate": OFFICIAL_HZ,
            "official_epoch_first_sample": fif["first_sample"],
            "official_epoch_last_sample": fif["last_sample"],
            "sample_rate": NATIVE_HZ, "n_samples": 3 * NATIVE_HZ,
            "onset": predicted_native / NATIVE_HZ + IMAGERY_DELAY_S,
            "onset_basis": "predicted from official 500 Hz event + 5 s; not native-trigger verified",
            "predicted_trial_native_sample": predicted_native,
            "native_trigger_verified": False,
            "eeg_samples_extracted": False,
            "source_evidence_dir": f"catalog/chinese-sources/run-{run}",
            "source_identity": edf_identity,
            "source_location_status": "retained Word, original Excel row, event layout and EDF header verified",
        })
    result = {
        "run": run, "recording_id": run_id, "participant_id": "sub-01",
        "original_trials": len(rows) - 1, "retained_trials": len(trials),
        "not_retained_original_trials": len(rejected),
        "not_retained_original_trial_indices_zero": rejected,
        "official_selection_mapping_verified": True,
        "native_trigger_verified": False, "eeg_samples_extracted": False,
        "edf_identity": edf_identity, "fif_identity": fif_identity,
        "stimulus_identity": stimulus_identity, "trials": trials,
    }
    write_json(run_evidence / "catalog-run.json", result)
    return result


def summarize(catalog_dir, evidence, expected_runs):
    results = []
    for run in expected_runs:
        path = evidence / f"run-{run}" / "catalog-run.json"
        if path.exists():
            results.append(json.loads(path.read_text()))
    trials = [trial for result in results for trial in result["trials"]]
    ids = [trial["trial_id"] for trial in trials]
    if len(ids) != len(set(ids)):
        raise SourceError("Duplicate catalog trial identity")
    text_counts = Counter(t["text"] for t in trials)
    summary = {
        "dataset": "Chisco OpenNeuro ds005170", "snapshot_ref": SOURCE_REF,
        "participant_id": "sub-01", "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "expected_runs": expected_runs, "completed_runs": [r["run"] for r in results],
        "pending_runs": sorted(set(expected_runs) - {r["run"] for r in results}),
        "retained_trials": len(trials), "unique_exact_sentences": len(text_counts),
        "duplicate_sentence_occurrences": sum(c - 1 for c in text_counts.values()),
        "sentences_occurring_more_than_once": sum(c > 1 for c in text_counts.values()),
        "original_trials_in_completed_runs": sum(r["original_trials"] for r in results),
        "not_retained_trials_in_completed_runs": sum(r["not_retained_original_trials"] for r in results),
        "native_triggers_verified_by_this_catalog": 0,
        "eeg_excerpts_extracted_by_this_catalog": 0,
        "duplicate_policy": "Retain every actual trial identity; exact text deduplication is reported separately.",
        "not_retained_policy": "Exclude source XLSX rows absent from official retained selection; preserve original indices.",
        "timing_status": "Official epoch-event layout and 500 Hz bounds verified; predicted native positions need trigger verification at extraction.",
        "whole_EDF_FIF_hash_verified": False,
        "source_tree_sha": json.loads((evidence / "source-tree.json").read_text())["sha"],
        "per_run": [{k: v for k, v in r.items() if k not in ("trials", "edf_identity", "fif_identity", "stimulus_identity")} for r in results],
    }
    write_json(catalog_dir / "chinese-trials.json", {**summary, "trials": trials})
    write_json(catalog_dir / "chinese-summary.json", summary)
    write_json(catalog_dir / "chinese-duplicate-sentences.json", [
        {"text": text, "occurrences": count,
         "trial_ids": [t["trial_id"] for t in trials if t["text"] == text]}
        for text, count in sorted(text_counts.items()) if count > 1])
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--catalog-dir", type=Path, default=ROOT / "catalog")
    parser.add_argument("--prior-evidence", type=Path, default=Path("/workspace/eeg-expansion-20261014-v2/chinese/source-evidence"))
    parser.add_argument("--fetch", action="store_true")
    parser.add_argument("--cached-only", action="store_true", help="Parse only runs with prior official metadata")
    parser.add_argument("--runs", help="Comma-separated actual run numbers, default all source runs")
    parser.add_argument("--summary-only", action="store_true")
    args = parser.parse_args()
    catalog_dir = args.catalog_dir
    evidence = catalog_dir / "chinese-sources"
    seed_prior_evidence(args.prior_evidence, evidence)
    tree = json.loads((evidence / "source-tree.json").read_text())
    if tree.get("truncated"):
        raise SourceError("Cannot resolve source paths from truncated source tree")
    nodes = tree["tree"]
    expected = sorted({extract_run(n["path"]) for n in nodes
                       if n["path"].startswith("derivatives/preprocessed_fif/sub-01/")
                       and "_task-imagine_" in n["path"] and n["path"].endswith("_eeg.fif")})
    runs = [int(x) for x in args.runs.split(",")] if args.runs else expected
    if not set(runs).issubset(set(expected)):
        raise SourceError("Requested run absent in actual source tree")
    if args.cached_only:
        runs = [run for run in runs if (evidence / f"run-{run}" / "official-fif-metadata-selection-events.json").exists()]
    acq = CatalogAcquisition(evidence / "http-cache", offline=not args.fetch)
    failures = []
    if not args.summary_only:
        for run in runs:
            try:
                result = catalog_one_run(acq, nodes, run, evidence)
                summary = summarize(catalog_dir, evidence, expected)
                print(f"Chinese run {run}: {result['retained_trials']} retained / {result['original_trials']} original; catalog total {summary['retained_trials']}", flush=True)
            except Exception as exc:
                failure = {"run": run, "error_type": type(exc).__name__, "error": str(exc)}
                failures.append(failure)
                print(json.dumps(failure, ensure_ascii=False), flush=True)
    write_json(evidence / ("acquisition-manifest" + ("-runs-" + args.runs.replace(",", "_") if args.runs else "") + ".json"), acq.manifest)
    summary = summarize(catalog_dir, evidence, expected)
    write_json(catalog_dir / ("chinese-failures" + ("-runs-" + args.runs.replace(",", "_") if args.runs else "") + ".json"), failures)
    print(json.dumps({k: summary[k] for k in ("completed_runs", "pending_runs", "retained_trials", "unique_exact_sentences", "not_retained_trials_in_completed_runs")}, ensure_ascii=False), flush=True)
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())

