#!/usr/bin/env python3
"""Extract fixed Chinese case trials, exactly matching run and original trial.

Self-contained copy of the validated 2026-10-14 Chisco reader. Input schema:
cases.json is a list of {case_id, word, chinese: <full retained trial object>}.
Four process workers extract 3000 native samples of Fz/Cz/C3/C4 only after
official selection, exact Excel labels, calibrated native trigger and EDF+C
continuity checks. Failures remain explicit; no substitute trial is selected.
Full EDF record chunks support independent reconstruction without small channel
record files. Network requests retain proxy/TLS settings, 15 s deadlines and
at most two attempts. --fetch authorizes HTTP; default replays local caches only.
"""

from __future__ import annotations

import argparse
import csv
import fcntl
import hashlib
import io
import json
import multiprocessing
from collections import Counter
from concurrent.futures import ProcessPoolExecutor, wait, FIRST_COMPLETED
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
    temporary = path.with_name(path.name + f".tmp-{multiprocessing.current_process().pid}")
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
    enabled. There is no retry and no permission escalation in this program.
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


def resolve_signal(header: dict, name: str) -> dict:
    matches = [signal for signal in header["signals"] if signal["label"] == name]
    if len(matches) != 1:
        raise SourceError(f"EDF must identify exactly one actual {name} signal")
    signal = matches[0]
    if signal["sampling_hz"] != NATIVE_HZ:
        raise SourceError(f"EDF {name} native sampling differs from 1000 Hz")
    return signal


def read_signal_samples(acq: Acquisition, path: str, header: dict, signal: dict,
                        start: int, count: int, evidence: Path, basename: str,
                        unsigned=False):
    spr = signal["samples_per_record"]
    if start < 0 or count < 1 or start + count > header["records"] * spr:
        raise SourceError("Requested native samples exceed EDF bounds")
    pieces, ranges = [], []
    current, remaining = start, count
    while remaining:
        record, within = divmod(current, spr)
        n = min(remaining, spr - within)
        byte_start = (header["header_bytes"] + record * header["bytes_per_record"]
                      + signal["byte_offset_in_record"] + within * 2)
        byte_end = byte_start + n * 2 - 1
        raw = acq.get(source_url(path), byte_start, byte_end)
        fname = f"{basename}-record-{record}-samples-{within}-{within+n-1}.bin"
        (evidence / fname).write_bytes(raw)
        ranges.append({"file": fname, "byte_start": byte_start, "byte_end_inclusive": byte_end,
                       "record_zero": record, "first_native_sample": current,
                       "samples": n, "sha256": digest(raw)})
        pieces.append(np.frombuffer(raw, dtype="<u2" if unsigned else "<i2"))
        current += n
        remaining -= n
    return np.concatenate(pieces), ranges


def verify_edf_continuity(acq, path, header, start, count, evidence):
    """For EDF+C, confirm actual timekeeping TALs of the excerpt's records."""
    if not header["reserved"].startswith("EDF+C"):
        return {"format": "plain EDF", "sampling_axis": "continuous ordinary EDF records"}
    annotations = [s for s in header["signals"] if s["label"] == "EDF Annotations"]
    if len(annotations) != 1:
        raise SourceError("EDF+C must have exactly one timekeeping annotation signal")
    channel = annotations[0]
    samples_per_record = int(header["record_duration_s"] * NATIVE_HZ)
    first = start // samples_per_record
    last = (start + count - 1) // samples_per_record
    verified = []
    for record in range(first, last + 1):
        begin = header["header_bytes"] + record * header["bytes_per_record"] + channel["byte_offset_in_record"]
        end = begin + 2 * channel["samples_per_record"] - 1
        raw = acq.get(source_url(path), begin, end)
        # EDF+ TAL text uses all bytes of the annotation signal, not an int16
        # calibration. The first TAL is a signed onset followed by two 0x14s.
        tal = re.match(rb"([+-][0-9]+(?:\.[0-9]+)?)\x14\x14", raw)
        if tal is None:
            raise SourceError("Cannot parse actual EDF+C record timekeeping TAL")
        actual = float(tal[1])
        expected = record * header["record_duration_s"]
        if abs(actual - expected) > 0.5 / NATIVE_HZ:
            raise SourceError(f"EDF+C record {record} onset {actual} is not continuous expected {expected}")
        fname = f"annotation-record-{record}.bin"
        (evidence / fname).write_bytes(raw)
        verified.append({"record_zero": record, "actual_TAL_onset_s": actual,
                         "expected_continuous_onset_s": expected, "file": fname,
                         "byte_start": begin, "byte_end_inclusive": end, "sha256": digest(raw)})
    return {"format": "EDF+C", "actual_timekeeping_TALs_verified": verified}


def calibrated_uv(counts, signal: dict):
    units = {"uV": 1.0, "µV": 1.0, "μV": 1.0, "mV": 1000.0, "V": 1_000_000.0}
    if signal["unit"] not in units:
        raise SourceError(f"Unexpected EDF physical unit {signal['unit']!r}")
    dmin, dmax = signal["digital_min"], signal["digital_max"]
    pmin, pmax = signal["physical_min"], signal["physical_max"]
    if not (-32768 <= dmin < dmax <= 32767) or not np.isfinite([pmin,pmax]).all() or pmin >= pmax:
        raise SourceError("Invalid EDF calibration endpoints")
    if np.any(counts < dmin) or np.any(counts > dmax):
        raise SourceError("EDF samples fall outside header digital calibration range")
    return ((counts.astype(np.float64) - dmin) * ((pmax - pmin) / (dmax - dmin)) + pmin) * units[signal["unit"]]


class BatchAcquisition(Acquisition):
    """Coordinated byte cache; strict Range checks are inherited unchanged."""
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.attempt_failures = []

    def get(self, url, start=None, end=None, **kwargs):
        key = digest(f"{url}|{start}|{end}".encode())
        with (self.cache / f"{key}.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            for attempt in range(2):
                try:
                    return super().get(url, start, end, **kwargs)
                except (TimeoutError, OSError) as exc:
                    self.attempt_failures.append({"url": url, "byte_start": start,
                        "byte_end_inclusive": end, "attempt": attempt + 1,
                        "error_type": type(exc).__name__, "error": str(exc),
                        "response_status": getattr(exc, "code", None)})
                    if self.offline or attempt == 1:
                        raise
                    time.sleep(1)


RUN_BUNDLES = {}


def checked_source_bundle(root: Path, run: int):
    if run in RUN_BUNDLES:
        return RUN_BUNDLES[run]
    source = root / "catalog" / "chinese-sources" / f"run-{run}"
    fif = json.loads((source / "official-fif-metadata-selection-events.json").read_text())
    mapping = json.loads((source / "all-retained-stimulus-mapping.json").read_text())
    cells = json.loads((source / "stimuli-actual-cells.json").read_text())
    edf_identity = json.loads((source / "edf-source-identity.json").read_text())
    raw_header = (source / "edf-header.bin").read_bytes()
    header = parse_edf_header(raw_header)
    if header != json.loads((source / "edf-header.json").read_text()):
        raise SourceError("Parsed actual EDF header differs from catalog header")
    if header["reserved"].startswith("EDF+D"):
        raise SourceError("Discontinuous EDF+D is unsupported")
    if header["header_bytes"] + header["records"] * header["bytes_per_record"] != edf_identity["source_size"]:
        raise SourceError("Header recording extent differs from source annex identity")
    stimulus_raw = (source / "stimuli.xlsx").read_bytes()
    stimulus_identity = cells["source_identity"]
    if len(stimulus_raw) != stimulus_identity["source_size"] or hashlib.new(
            stimulus_identity["algorithm"].lower(), stimulus_raw).hexdigest() != stimulus_identity["source_digest_from_pointer"]:
        raise SourceError("Actual XLSX bytes differ from source annex identity")
    workbook = openpyxl.load_workbook(io.BytesIO(stimulus_raw), read_only=True, data_only=True)
    if len(workbook.sheetnames) != 1:
        raise SourceError("Expected exactly one original Excel worksheet")
    rows = [list(row) for row in workbook[workbook.sheetnames[0]].iter_rows(values_only=True)]
    workbook.close()
    if rows != cells["rows"]:
        raise SourceError("Original Excel bytes disagree with catalog cell evidence")
    tags = json.loads((source / "fif-tag-index.json").read_text())
    payloads = {}
    evidence_index = {}
    for entry in tags:
        if "payload_file" in entry:
            raw = (source / entry["payload_file"]).read_bytes()
            if len(raw) != entry["bytes"] or digest(raw) != entry["sha256"]:
                raise SourceError("Saved raw FIFF tag bytes fail their evidence digest")
            if entry["kind"] in (FIFF_SFREQ, FIFF_FIRST_SAMPLE, FIFF_LAST_SAMPLE,
                                  FIFF_MNE_EVENT_LIST, FIFF_MNE_EPOCHS_SELECTION):
                payloads.setdefault(entry["kind"], []).append((entry, raw))
            if entry["kind"] == FIFF_DESCRIPTION and entry["block_stack"] and entry["block_stack"][-1] == FIFFB_MNE_METADATA:
                payloads.setdefault("metadata", []).append((entry, raw))
            evidence_index[entry["payload_file"]] = {"path": str((source / entry["payload_file"]).relative_to(root)),
                                                     "sha256": digest(raw), "bytes": len(raw)}
    if len(payloads.get(FIFF_MNE_EPOCHS_SELECTION, [])) != 1 or len(payloads.get(FIFF_MNE_EVENT_LIST, [])) != 1 or len(payloads.get("metadata", [])) != 1:
        raise SourceError("Official raw selection/events/metadata tags not unique")
    selection = np.frombuffer(payloads[FIFF_MNE_EPOCHS_SELECTION][0][1], dtype=">i4").astype(np.int64).tolist()
    if selection != fif["selection_zero_based"]:
        raise SourceError("Official selection JSON disagrees with raw FIFF tag")
    records = metadata_records(payloads["metadata"][0][1])
    if records != fif["metadata"]:
        raise SourceError("Official metadata JSON disagrees with raw FIFF tag")
    ints = np.frombuffer(payloads[FIFF_MNE_EVENT_LIST][0][1], dtype=">i4").astype(np.int64)
    layouts = [ints.reshape(-1, 3), ints.reshape(3, -1).T]
    valid = [x for x in layouts if np.all(x[:, 2] == TRIGGER_VALUE) and np.all(x[:, 0] >= 0) and np.all(np.diff(x[:, 0]) > 0)]
    if len(valid) != 1 and not (len(valid) == 2 and np.array_equal(*valid)):
        raise SourceError("Raw official FIFF event orientation ambiguous")
    if valid[0].tolist() != fif["events"]:
        raise SourceError("Official events JSON disagree with raw FIFF event tag")
    if fif["sampling_hz"] != OFFICIAL_HZ or fif["first_sample"] != 2500 or fif["last_sample"] != 4150:
        raise SourceError("Official imagery epoch bounds unexpectedly changed")
    for entry, raw in payloads.get(FIFF_SFREQ, []):
        dtype = {FIFFT_FLOAT: ">f4", FIFFT_DOUBLE: ">f8"}.get(entry["type"])
        if dtype is None or not np.all(np.frombuffer(raw, dtype=dtype) == OFFICIAL_HZ):
            raise SourceError("Actual official sampling frequency differs from 500 Hz")
    verified_mapping = verify_stimulus_mapping(rows, fif)
    if verified_mapping != mapping:
        raise SourceError("Catalog mapping disagrees with recomputed original Excel and FIFF selection")
    for name in (*CHANNELS, "Trigger"):
        resolve_signal(header, name)
    for name in ("edf-header.bin", "edf-header.json", "edf-source-identity.json", "fif-source-identity.json",
                 "stimuli.xlsx", "stimuli-actual-cells.json", "official-fif-metadata-selection-events.json",
                 "all-retained-stimulus-mapping.json", "fif-tag-index.json"):
        raw = (source / name).read_bytes()
        evidence_index[name] = {"path": str((source / name).relative_to(root)), "sha256": digest(raw), "bytes": len(raw)}
    bundle = {"header": header, "identity": edf_identity, "mapping": mapping,
              "source_catalogue_evidence_index": evidence_index}
    RUN_BUNDLES[run] = bundle
    return bundle


def counts_from_excerpt(excerpt, excerpt_start, header, signal, native_start, count):
    pieces, ranges = [], []
    current, remaining = native_start, count
    while remaining:
        record, within = divmod(current, signal["samples_per_record"])
        n = min(remaining, signal["samples_per_record"] - within)
        begin = (header["header_bytes"] + record * header["bytes_per_record"]
                 + signal["byte_offset_in_record"] + 2 * within)
        end = begin + 2 * n - 1
        relative = begin - excerpt_start
        if relative < 0 or relative + 2 * n > len(excerpt):
            raise SourceError("Channel range outside saved full EDF chunk")
        raw = excerpt[relative:relative + 2 * n]
        pieces.append(np.frombuffer(raw, dtype="<i2"))
        ranges.append({"file": "source-evidence/imagery-full-record-excerpt.bin", "byte_start": begin,
                       "byte_end_inclusive": end, "excerpt_byte_offset": relative,
                       "record_zero": record, "first_native_sample": current, "samples": n,
                       "sha256": digest(raw)})
        current += n
        remaining -= n
    return np.concatenate(pieces), ranges


def continuity_from_excerpt(excerpt, excerpt_start, header, first_record, last_record):
    if not header["reserved"].startswith("EDF+C"):
        return {"format": "plain EDF", "sampling_axis": "continuous ordinary EDF records"}
    channels = [s for s in header["signals"] if s["label"] == "EDF Annotations"]
    if len(channels) != 1:
        raise SourceError("EDF+C timekeeping annotation signal ambiguous")
    channel = channels[0]
    verified = []
    for record in range(first_record, last_record + 1):
        begin = header["header_bytes"] + record * header["bytes_per_record"] + channel["byte_offset_in_record"]
        nbytes = 2 * channel["samples_per_record"]
        relative = begin - excerpt_start
        raw = excerpt[relative:relative + nbytes]
        if len(raw) != nbytes:
            raise SourceError("Missing annotation bytes in full EDF record chunk")
        tal = re.match(rb"([+-][0-9]+(?:\.[0-9]+)?)\x14\x14", raw)
        if tal is None:
            raise SourceError("Cannot parse actual EDF+C timekeeping TAL")
        actual = float(tal[1])
        expected = record * header["record_duration_s"]
        if abs(actual - expected) > 0.5 / NATIVE_HZ:
            raise SourceError(f"EDF+C record {record} is discontinuous")
        verified.append({"record_zero": record, "actual_TAL_onset_s": actual,
                         "expected_continuous_onset_s": expected,
                         "file": "source-evidence/imagery-full-record-excerpt.bin",
                         "byte_start": begin, "byte_end_inclusive": begin + nbytes - 1,
                         "excerpt_byte_offset": relative, "sha256": digest(raw)})
    return {"format": "EDF+C", "actual_timekeeping_TALs_verified": verified}


def extract_case(job):
    root = Path(job["root"])
    case = job["case"]
    selected = case["chinese"]
    case_id, word = case["case_id"], case["word"]
    if not re.fullmatch(r"EEGPAIR-\d{4}", case_id):
        raise SourceError("Unexpected case_id format")
    out = root / "eeg" / "chinese" / case_id
    evidence = out / "source-evidence"
    evidence.mkdir(parents=True, exist_ok=True)
    acq = BatchAcquisition(root / "eeg" / "chinese" / "http-cache", offline=not job["fetch"])
    try:
        bundle = checked_source_bundle(root, selected["run"])
        header, identity, mapping = bundle["header"], bundle["identity"], bundle["mapping"]
        matching = [e for e in mapping["mapping"] if e["original_trial_zero"] == selected["original_trial_zero"]
                    and e["retained_epoch_zero"] == selected["retained_epoch_zero"]]
        if len(matching) != 1:
            raise SourceError("Chosen original trial and retained epoch are not an exact official match")
        entry = matching[0]
        if entry["text"] != selected["text"] or entry["official_event"] != selected["official_event"] or entry["excel_row_one_based"] != selected["excel_row_one_based"]:
            raise SourceError("Fixed chosen source trial differs from actual official metadata")
        if word not in entry["text"]:
            raise SourceError("Shared word absent from exact chosen Chinese sentence")
        if identity["path"] != selected["eeg_file"] or selected["source_file"] != identity["path"]:
            raise SourceError("Fixed chosen EDF path differs from actual source identity")
        if selected["trial_id"] != f"chisco-sub01-run{selected['run']:02d}-trial{entry['original_trial_zero']:04d}":
            raise SourceError("Chosen global trial identity disagrees with run and original trial")
        edf_path = identity["path"]
        official_sample = entry["official_event"][0]
        predicted = official_sample * (NATIVE_HZ // OFFICIAL_HZ)
        trigger = resolve_signal(header, "Trigger")
        if not trigger["digital_min"] < trigger["digital_max"] or not trigger["physical_min"] < trigger["physical_max"]:
            raise SourceError("Invalid actual trigger calibration endpoints")
        search_start = max(0, predicted - 5)
        trigger_counts, trigger_ranges = read_signal_samples(acq, edf_path, header, trigger,
            search_start, 12, evidence, "actual-trigger", unsigned=False)
        trigger_codes = ((trigger_counts.astype(np.float64) - trigger["digital_min"])
            * ((trigger["physical_max"] - trigger["physical_min"])
               / (trigger["digital_max"] - trigger["digital_min"])) + trigger["physical_min"])
        edges = np.flatnonzero(np.isclose(trigger_codes[1:], TRIGGER_VALUE, rtol=0, atol=1e-6)
                              & np.isclose(trigger_codes[:-1], TRIGGER_BASE, rtol=0, atol=1e-6)) + 1
        native_edges = search_start + edges
        near = native_edges[np.abs(native_edges - predicted) <= 1]
        if len(near) != 1:
            raise SourceError("No unique calibrated native 65280->65380 edge within 1 native sample of official event")
        actual_trial = int(near[0])
        imagery_sample = actual_trial + IMAGERY_DELAY_S * NATIVE_HZ
        count = WINDOW_S * NATIVE_HZ
        native_per_record = int(header["record_duration_s"] * NATIVE_HZ)
        if abs(native_per_record - header["record_duration_s"] * NATIVE_HZ) > 1e-8:
            raise SourceError("EDF records do not contain integer native samples")
        first_record = imagery_sample // native_per_record
        last_record = (imagery_sample + count - 1) // native_per_record
        if last_record >= header["records"]:
            raise SourceError("Chosen exact imagery window exceeds EDF extent")
        excerpt_begin = header["header_bytes"] + first_record * header["bytes_per_record"]
        excerpt_end = header["header_bytes"] + (last_record + 1) * header["bytes_per_record"] - 1
        excerpt = acq.get(source_url(edf_path), excerpt_begin, excerpt_end, max_bytes=4_000_000)
        (evidence / "imagery-full-record-excerpt.bin").write_bytes(excerpt)
        continuity = continuity_from_excerpt(excerpt, excerpt_begin, header, first_record, last_record)
        data, native, channel_evidence = {}, [], {}
        for name in CHANNELS:
            signal_header = resolve_signal(header, name)
            counts, ranges = counts_from_excerpt(excerpt, excerpt_begin, header, signal_header, imagery_sample, count)
            data[name] = calibrated_uv(counts, signal_header)
            native.append(counts)
            channel_evidence[name] = {"signal_header": signal_header, "ranges": ranges,
                                      "native_first_sample": imagery_sample, "samples": count}
        if any(m["response_status"] != 206 or m["source_size_advertised"] != identity["source_size"]
               or m["url"] != source_url(edf_path) for m in acq.manifest):
            raise SourceError("Actual Range response differs from exact EDF source identity size/path")
        csv_path = out / "chinese-raw.csv"
        temporary_csv = out / "chinese-raw.csv.tmp"
        with temporary_csv.open("w", newline="", encoding="utf-8") as handle:
            writer = csv.writer(handle)
            writer.writerow(["time_s"] + [f"{name}_uV" for name in CHANNELS])
            for i in range(count):
                writer.writerow([f"{i / NATIVE_HZ:.9f}"] + [f"{data[name][i]:.9f}" for name in CHANNELS])
        temporary_csv.replace(csv_path)
        npz_path = out / "native-counts.npz"
        np.savez_compressed(npz_path, native_counts=np.column_stack(native).astype("<i2"),
                            channels=np.array(CHANNELS), native_sample_start=np.array(imagery_sample, dtype=np.int64),
                            sampling_hz=np.array(NATIVE_HZ, dtype=np.int64))
        info = {
            "case_id": case_id, "word": word, "trial_id": selected["trial_id"],
            "original_chinese_text": selected["text"], "run": selected["run"],
            "selected_source_trial": {**entry, "trial_id": selected["trial_id"], "run": selected["run"]},
            "selection_before_EEG_read": True, "exact_original_trial_selected": True,
            "edf_path": edf_path, "source_identity": identity,
            "source_catalogue_evidence_index": bundle["source_catalogue_evidence_index"],
            "metadata_mapping_checks": {k: v for k, v in mapping.items() if k != "mapping"},
            "official_trial_sample_500hz": official_sample,
            "actual_trial_trigger_sample_1000hz": actual_trial,
            "native_trigger_verified": True,
            "actual_trial_trigger_seconds": actual_trial / NATIVE_HZ,
            "official_minus_native_trial_seconds": official_sample / OFFICIAL_HZ - actual_trial / NATIVE_HZ,
            "actual_trigger_search_native_int16": trigger_counts.tolist(),
            "actual_trigger_search_physical_codes": trigger_codes.tolist(),
            "actual_trigger_signal_header": trigger,
            "actual_trigger_search_start_sample": search_start, "trigger_ranges": trigger_ranges,
            "imagery_delay_s": IMAGERY_DELAY_S, "imagery_start_sample": imagery_sample,
            "imagery_start_seconds": imagery_sample / NATIVE_HZ,
            "sampling_hz": NATIVE_HZ, "window_s_half_open": [0, WINDOW_S], "samples": count,
            "record_timekeeping": continuity,
            "imagery_full_record_excerpt": {"file": "source-evidence/imagery-full-record-excerpt.bin",
                "byte_start": excerpt_begin, "byte_end_inclusive": excerpt_end,
                "first_record_zero": first_record, "last_record_zero": last_record,
                "sha256": digest(excerpt), "bytes": len(excerpt),
                "downloaded_all_signals_in_these_records": True, "whole_EDF_downloaded": False},
            "channels": channel_evidence, "csv_sha256": digest(csv_path.read_bytes()),
            "native_counts_npz_sha256": digest(npz_path.read_bytes()),
            "transformations": ["individual EDF digital-to-physical calibration", "physical unit converted to microvolts"],
            "no_added_filter_baseline_normalization_average_reference_resampling": True,
            "whole_EDF_hash_independently_verified": False,
            "not_isolated_word_experiment": True,
        }
        write_json(out / "chinese-extraction.json", info)
        return {"case_id": case_id, "word": word, "trial_id": selected["trial_id"],
                "status": "completed", "csv": str(csv_path.relative_to(root)),
                "samples_per_channel": count, "channels": list(CHANNELS),
                "native_trigger_verified": True, "whole_EDF_hash_independently_verified": False}
    except Exception as exc:
        failure = {"case_id": case_id, "word": word, "trial_id": selected["trial_id"],
                   "status": "failed", "error_type": type(exc).__name__, "error": str(exc),
                   "substitute_trial_selected": False}
        write_json(out / "chinese-failure.json", failure)
        return failure
    finally:
        write_json(out / "source-acquisition-manifest.json", acq.manifest)
        if acq.attempt_failures:
            write_json(out / "source-acquisition-errors.json", acq.attempt_failures)


def validate_cases(cases, catalog):
    if not isinstance(cases, list) or not cases:
        raise SourceError("Expected nonempty fixed cases.json top-level list")
    lookup = {t["trial_id"]: t for t in catalog["trials"]}
    ids = []
    for case in cases:
        ids.append(case["case_id"])
        selected = case["chinese"]
        original = lookup.get(selected["trial_id"])
        if original is None:
            raise SourceError("Fixed Chinese trial absent from verified retained catalog")
        for key in ("text", "run", "participant_id", "recording_id", "original_trial_zero",
                    "retained_epoch_zero", "excel_row_one_based", "official_event", "source_file", "eeg_file"):
            if selected[key] != original[key]:
                raise SourceError(f"Fixed chosen case differs from catalog field {key}")
        if not isinstance(case["word"], str) or case["word"] not in original["text"]:
            raise SourceError("Fixed word is absent from exact Chinese sentence")
    if len(ids) != len(set(ids)):
        raise SourceError("Duplicate fixed case identity")


def write_status(root, cases, results, selection_hash):
    completed = [r for r in results if r["status"] == "completed"]
    failed = [r for r in results if r["status"] == "failed"]
    completed_ids = {r["case_id"] for r in results}
    status = {"generated_at_utc": datetime.now(timezone.utc).isoformat(),
              "fixed_selected_cases": len(cases), "completed_cases": len(completed), "failed_cases": len(failed),
              "pending_case_ids": [c["case_id"] for c in cases if c["case_id"] not in completed_ids],
              "selection_snapshot_sha256": selection_hash,
              "selected_chinese_trials_unique": len({c["chinese"]["trial_id"] for c in cases}),
              "selected_exact_chinese_sentences_unique": len({c["chinese"]["text"] for c in cases}),
              "csv_values_excluding_time": len(completed) * WINDOW_S * NATIVE_HZ * len(CHANNELS),
              "whole_EDF_hash_independently_verified": False,
              "substitute_trials_selected": 0,
              "completed": sorted(completed, key=lambda r: r["case_id"]),
              "failed": sorted(failed, key=lambda r: r["case_id"])}
    write_json(root / "eeg" / "chinese-extraction-status.json", status)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--cases", type=Path, default=ROOT / "catalog" / "pairing" / "cases.json")
    parser.add_argument("--fetch", action="store_true")
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--limit", type=int)
    parser.add_argument("--case-ids", help="Comma-separated fixed case identities for deterministic replays")
    parser.add_argument("--resume-failed", action="store_true", help="Preserve completed cases and retry the exact failed selection")
    parser.add_argument("--max-consecutive-503", type=int, default=3, help="Stop new network work after this many consecutive proxy/service errors")
    args = parser.parse_args()
    root = args.root
    cases = json.loads(args.cases.read_text())
    if args.limit is not None:
        cases = cases[:args.limit]
    if args.case_ids:
        wanted = set(args.case_ids.split(","))
        cases = [c for c in cases if c["case_id"] in wanted]
        if {c["case_id"] for c in cases} != wanted:
            raise SourceError("Requested case identity absent from fixed selection")
    catalog = json.loads((root / "catalog" / "chinese-trials.json").read_text())
    validate_cases(cases, catalog)
    out = root / "eeg" / "chinese"
    out.mkdir(parents=True, exist_ok=True)
    selection = [{"case_id": c["case_id"], "word": c["word"], "chinese": c["chinese"]} for c in cases]
    snapshot_path = out / "selected-cases-source.json"
    if not args.resume_failed:
        write_json(snapshot_path, selection)
    elif not snapshot_path.exists() or json.loads(snapshot_path.read_text()) != selection:
        raise SourceError("Resume fixed source selection differs from original selection snapshot")
    selection_hash = digest((out / "selected-cases-source.json").read_bytes())
    results = []
    previous_failed = {}
    pending = cases
    if args.resume_failed:
        status_path = root / "eeg" / "chinese-extraction-status.json"
        previous = json.loads(status_path.read_text())
        if previous["selection_snapshot_sha256"] != selection_hash or previous["fixed_selected_cases"] != len(cases):
            raise SourceError("Previous extraction status differs from fixed selection")
        for result in previous["completed"]:
            case_dir = out / result["case_id"]
            info = json.loads((case_dir / "chinese-extraction.json").read_text())
            if digest((case_dir / "chinese-raw.csv").read_bytes()) != info["csv_sha256"] or digest((case_dir / "native-counts.npz").read_bytes()) != info["native_counts_npz_sha256"]:
                raise SourceError("Completed case files changed; do not silently overwrite a completed result")
        results = list(previous["completed"])
        previous_failed = {r["case_id"]: r for r in previous["failed"]}
        completed_ids = {r["case_id"] for r in results}
        pending = [c for c in cases if c["case_id"] not in completed_ids]
        history_path = out / "recovery-history.json"
        history = json.loads(history_path.read_text()) if history_path.exists() else []
        if len(history) >= 2:
            raise SourceError("Two bounded recovery rounds already attempted; no permanent retries")
        history.append({"round": len(history) + 1, "started_at_utc": datetime.now(timezone.utc).isoformat(),
                        "workers": args.workers, "exact_retry_case_ids": [c["case_id"] for c in pending],
                        "prior_completed_cases": len(results), "prior_failed_cases": len(previous_failed)})
        write_json(history_path, history)
    write_status(root, cases, results, selection_hash)
    context = multiprocessing.get_context("fork")
    attempted_ids = set()
    consecutive_503 = 0
    circuit_open = False
    iterator = iter(pending)
    with ProcessPoolExecutor(max_workers=max(1, min(args.workers, 4)), mp_context=context) as executor:
        jobs = {}
        def submit_next():
            case = next(iterator, None)
            if case is not None:
                jobs[executor.submit(extract_case, {"root": str(root), "case": case, "fetch": args.fetch})] = case
        for _ in range(max(1, min(args.workers, 4))):
            submit_next()
        while jobs:
            finished, _ = wait(jobs, return_when=FIRST_COMPLETED)
            for future in finished:
                case = jobs.pop(future)
                attempted_ids.add(case["case_id"])
                try:
                    result = future.result()
                except Exception as exc:
                    result = {"case_id": case["case_id"], "word": case["word"], "trial_id": case["chinese"]["trial_id"],
                              "status": "failed", "error_type": type(exc).__name__, "error": str(exc),
                              "substitute_trial_selected": False}
                results.append(result)
                if result["status"] == "failed" and "HTTP Error 503" in result["error"]:
                    consecutive_503 += 1
                else:
                    consecutive_503 = 0
                if args.fetch and consecutive_503 >= args.max_consecutive_503:
                    circuit_open = True
                write_status(root, cases, results, selection_hash)
                print(json.dumps({"progress": f"{len(results)}/{len(cases)}", **result}, ensure_ascii=False), flush=True)
                if not circuit_open:
                    submit_next()
    if circuit_open:
        for case in pending:
            if case["case_id"] not in attempted_ids:
                original_failure = previous_failed.get(case["case_id"], {
                    "case_id": case["case_id"], "word": case["word"], "trial_id": case["chinese"]["trial_id"],
                    "status": "failed", "error_type": "NetworkCircuitOpen", "error": "Network circuit open after consecutive HTTP503", "substitute_trial_selected": False})
                results.append({**original_failure, "retry_not_attempted_circuit_breaker": True})
        write_status(root, cases, results, selection_hash)
        print("Stopped new requests after consecutive HTTP503; exact pending source failures preserved.", flush=True)
    if args.resume_failed:
        history[-1].update({"finished_at_utc": datetime.now(timezone.utc).isoformat(),
            "actually_retried_case_ids": sorted(attempted_ids), "circuit_open": circuit_open,
            "completed_cases_after_round": sum(r["status"] == "completed" for r in results),
            "failed_cases_after_round": sum(r["status"] == "failed" for r in results)})
        write_json(history_path, history)
    failed = sum(r["status"] == "failed" for r in results)
    print(f"Chinese extraction completed: {len(results)-failed}/{len(cases)}; failed: {failed}", flush=True)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())

