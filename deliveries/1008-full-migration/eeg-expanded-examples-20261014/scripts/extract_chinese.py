#!/usr/bin/env python3
"""Resolve Chisco stimuli and extract native, individually calibrated EEG.

The default command is OFFLINE: it writes a pending source-location plan only.
Use --fetch only when network execution has been explicitly enabled. No sentence
index from textmaps is ever interpreted as a trial index. Dependencies: numpy,
openpyxl. Source: OpenNeuroDatasets/ds005170, snapshot 1.0.1.

This is a strict, narrow FIFF tag reader, not a general MNE replacement. It reads
the documented standard epoch event-list, selection and metadata tags without
fetching the very large epoch data matrix. Unexpected tags/structure fail closed.
The official FIF is used for labels/timing only; output samples come from EDF.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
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
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n")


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


def extract_trial(acq, candidate, mapping, edf_path, header, identity, output, run_evidence):
    entries = [entry for entry in mapping["mapping"] if entry["text"] == candidate["chinese_text"]]
    if not entries:
        raise SourceError("Fixed candidate sentence is not a retained official epoch")
    # When a sentence was repeated, choose the first retained occurrence before
    # reading any EEG. All matching source trials are preserved for review.
    entry = entries[0]
    out = output / f"{candidate['id']}-{candidate['shared_word']}"
    evidence = out / "source-evidence"
    evidence.mkdir(parents=True, exist_ok=True)
    official_trial_sample = entry["official_event"][0]
    predicted = official_trial_sample * (NATIVE_HZ // OFFICIAL_HZ)
    trigger = resolve_signal(header, "Trigger")
    search_start = max(0, predicted - 5)
    trigger_counts, trigger_ranges = read_signal_samples(
        acq, edf_path, header, trigger, search_start, 12, evidence, "actual-trigger", unsigned=False)
    # This EDF encodes Trigger as calibrated physical codes. Its native integer
    # endpoints are -32768 and +32767, while physical endpoints are 65280 and
    # 65380. Interpreting raw uint16 as event values would be incorrect.
    trigger_codes = ((trigger_counts.astype(np.float64) - trigger["digital_min"])
                     * ((trigger["physical_max"] - trigger["physical_min"])
                        / (trigger["digital_max"] - trigger["digital_min"]))
                     + trigger["physical_min"])
    edges = np.flatnonzero(np.isclose(trigger_codes[1:], TRIGGER_VALUE, rtol=0, atol=1e-6)
                           & np.isclose(trigger_codes[:-1], TRIGGER_BASE, rtol=0, atol=1e-6)) + 1
    native_edges = search_start + edges
    near = native_edges[np.abs(native_edges - predicted) <= 1]
    if len(near) != 1:
        raise SourceError("Cannot establish unique actual 65280→65380 trigger within 1 native sample of official event")
    actual_trial = int(near[0])
    imagery_sample = actual_trial + IMAGERY_DELAY_S * NATIVE_HZ
    count = WINDOW_S * NATIVE_HZ
    native_per_record = int(header["record_duration_s"] * NATIVE_HZ)
    if abs(native_per_record - header["record_duration_s"] * NATIVE_HZ) > 1e-8:
        raise SourceError("EDF records do not contain integer native samples")
    first_record = imagery_sample // native_per_record
    last_record = (imagery_sample + count - 1) // native_per_record
    excerpt_begin = header["header_bytes"] + first_record * header["bytes_per_record"]
    excerpt_end = header["header_bytes"] + (last_record + 1) * header["bytes_per_record"] - 1
    excerpt = acq.get(source_url(edf_path), excerpt_begin, excerpt_end, max_bytes=4_000_000)
    (evidence / "imagery-full-record-excerpt.bin").write_bytes(excerpt)
    covered = CoveredRange(acq, source_url(edf_path), excerpt_begin, excerpt)
    continuity = verify_edf_continuity(covered, edf_path, header, imagery_sample, count, evidence)
    data, channel_evidence = {}, {}
    for name in CHANNELS:
        signal = resolve_signal(header, name)
        counts, ranges = read_signal_samples(covered, edf_path, header, signal,
                                            imagery_sample, count, evidence, name)
        data[name] = calibrated_uv(counts, signal)
        channel_evidence[name] = {"signal_header": signal, "ranges": ranges,
                                  "native_first_sample": imagery_sample, "samples": count}
    # Only publish a CSV after all mandatory mappings, triggers and calibrations pass.
    csv_path = out / "chinese-raw.csv"
    with csv_path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["time_s"] + [f"{name}_uV" for name in CHANNELS])
        for i in range(count):
            writer.writerow([f"{i / NATIVE_HZ:.9f}"] + [f"{data[name][i]:.9f}" for name in CHANNELS])
    info = {"id": candidate["id"], "shared_word": candidate["shared_word"],
            "original_chinese_text": candidate["chinese_text"], "selected_source_trial": entry,
            "all_retained_exact_sentence_matches": entries, "selection_before_EEG_read": True,
            "edf_path": edf_path, "source_identity": identity,
            "run_evidence_relative": str(run_evidence.relative_to(output)),
            "metadata_mapping_checks": {k:v for k,v in mapping.items() if k != "mapping"},
            "official_trial_sample_500hz": official_trial_sample,
            "actual_trial_trigger_sample_1000hz": actual_trial,
            "actual_trial_trigger_seconds": actual_trial / NATIVE_HZ,
            "official_minus_native_trial_seconds": official_trial_sample / OFFICIAL_HZ - actual_trial / NATIVE_HZ,
            "actual_trigger_search_native_int16": trigger_counts.tolist(),
            "actual_trigger_search_physical_codes": trigger_codes.tolist(),
            "actual_trigger_signal_header": trigger,
            "actual_trigger_search_start_sample": search_start, "trigger_ranges": trigger_ranges,
            "imagery_delay_s": IMAGERY_DELAY_S, "imagery_start_sample": imagery_sample,
            "imagery_start_seconds": imagery_sample / NATIVE_HZ,
            "sampling_hz": NATIVE_HZ, "window_s_half_open": [0, WINDOW_S], "samples": count,
            "record_timekeeping": continuity,
            "imagery_full_record_excerpt": {"file": "imagery-full-record-excerpt.bin",
                "byte_start": excerpt_begin, "byte_end_inclusive": excerpt_end,
                "first_record_zero": first_record, "last_record_zero": last_record,
                "sha256": digest(excerpt), "downloaded_all_signals_in_these_records": True,
                "whole_EDF_downloaded": False},
            "channels": channel_evidence, "csv_sha256": digest(csv_path.read_bytes()),
            "transformations": ["individual EDF digital-to-physical calibration", "physical unit converted to microvolts"],
            "no_added_filter_baseline_normalization_average_reference_resampling": True,
            "whole_EDF_hash_independently_verified": False,
            "not_isolated_word_experiment": True}
    write_json(out / "chinese-extraction.json", info)
    return info


def offline_plan(candidates: list, output: Path):
    plan = {"status": "pending_source_acquisition", "real_CSVs_created": 0,
            "source_repo": SOURCE_REPO, "source_ref": SOURCE_REF,
            "requested_window": "imagery task [0,3) seconds; 3000 points at native 1000 Hz",
            "required_channels": list(CHANNELS),
            "source_location_strategy": [
                "Read actual recursive snapshot Git tree; preserve exact source run filenames.",
                "Scan original textdataset/split_data_*.xlsx A cells for exact fixed candidate sentences.",
                "Read official FIF metadata, retained selection, events, sfreq and epoch bounds using sparse tag reads.",
                "Verify every retained metadata label equals Excel A[original selection + one header row].",
                "Read each EDF's own header; independently resolve channel names and calibration.",
                "Verify actual unsigned 65280→65380 native trigger within 1 ms of official 500 Hz event.",
                "Extract native trigger+5000 samples through +7999, retain original bytes and individual header calibration.",
                "Save calibration CSV only after all mandatory checks pass; record failures without fabricated data."],
            "candidates": [{"id": c["id"], "shared_word": c["shared_word"],
                            "chinese_text": c["chinese_text"], "exact_run": None,
                            "actual_Excel_row": None, "retained_epoch": None,
                            "original_trial_selection": None, "native_trigger": None,
                            "state": "unresolved; textmaps proves existence only"} for c in candidates],
            "limitations": ["No source waveform has been downloaded or verified in this offline planning step.",
                            "FIFF parser requires known uncompressed standard epoch tags; unusual metadata fails closed.",
                            "Partial EDF/FIF byte evidence does not verify the complete large source file hash."]}
    write_json(output / "source-location-plan.json", plan)
    return plan


def run_acquisition(candidates, output, offline_cache=False):
    evidence = output / "source-evidence"
    evidence.mkdir(parents=True, exist_ok=True)
    acq = Acquisition(evidence / "http-cache", offline=offline_cache)
    completed, failures = [], []
    try:
        tree = get_source_tree(acq, evidence)
        nodes = tree["tree"]
        workbooks = [n for n in nodes if re.fullmatch(r"textdataset/split_data_\d+\.xlsx", n["path"])]
        if not workbooks:
            raise SourceError("No original stimulus workbooks found in snapshot tree")
        wanted = {c["chinese_text"] for c in candidates}
        matches = {text: [] for text in wanted}
        workbook_cache = {}
        for node in sorted(workbooks, key=lambda n: int(re.search(r"(\d+)\.xlsx$",n["path"])[1])):
            run = int(re.search(r"(\d+)\.xlsx$", node["path"])[1])
            run_evidence = evidence / f"run-{run}"
            run_evidence.mkdir(exist_ok=True)
            identity = annex_identity(acq, node)
            raw = acq.get(source_url(node["path"]), max_bytes=2_000_000)
            rows = read_stimuli(raw, run_evidence, identity)
            workbook_cache[run] = (rows, run_evidence)
            for excel_row, row in enumerate(rows, 1):
                if row and row[0] in wanted:
                    matches[row[0]].append({"run": run, "excel_row_one_based": excel_row, "actual_A": row[0]})
        write_json(evidence / "candidate-original-Excel-matches.json", matches)
        print(f"Scanned {len(workbooks)} actual source stimulus workbooks; exact sentence locations saved.", flush=True)
        for text in wanted:
            if not matches[text]:
                failures.append({"chinese_text": text, "error": "Fixed sentence absent in actual original Excel stimuli"})
        run_cache = {}
        for candidate in candidates:
            try:
                choices = matches[candidate["chinese_text"]]
                if not choices:
                    raise SourceError("No exact source Excel sentence")
                # Fixed deterministic metadata-only ordering, before any EEG read.
                choices = sorted(choices, key=lambda x:(x["run"], x["excel_row_one_based"]))
                chosen = None
                for match in choices:
                    run = match["run"]
                    if run not in run_cache:
                        print(f"Resolving fixed Chinese candidate run {run}: official imagine FIF and native EDF.", flush=True)
                        rows, run_evidence = workbook_cache[run]
                        edfs = [n for n in nodes if n["path"].startswith("sub-01/")
                                and "_task-imagine_" in n["path"]
                                and n["path"].endswith("_eeg.edf") and extract_run(n["path"]) == run]
                        fifs = [n for n in nodes if n["path"].startswith("derivatives/preprocessed_fif/sub-01/")
                                and "_task-imagine_" in n["path"]
                                and n["path"].endswith("_eeg.fif") and extract_run(n["path"]) == run]
                        if len(edfs) != 1 or len(fifs) != 1:
                            raise SourceError(f"Run {run}: cannot uniquely resolve actual EDF and FIF filenames")
                        edf_identity = annex_identity(acq, edfs[0])
                        fif_identity = annex_identity(acq, fifs[0])
                        fif = parse_fif(acq, fifs[0]["path"], fif_identity, run_evidence)
                        mapping = verify_stimulus_mapping(rows, fif)
                        write_json(run_evidence / "all-retained-stimulus-mapping.json", mapping)
                        header = read_edf_header(acq, edfs[0]["path"], edf_identity, run_evidence)
                        run_cache[run] = (mapping, edfs[0]["path"], header, edf_identity, run_evidence)
                    bundle = run_cache[run]
                    if any(e["text"] == candidate["chinese_text"] for e in bundle[0]["mapping"]):
                        chosen = bundle
                        break
                if chosen is None:
                    raise SourceError("Sentence not retained in official FIF; no substitution made")
                info = extract_trial(acq, candidate, *chosen[:4], output, chosen[4])
                completed.append({"id": candidate["id"], "word": candidate["shared_word"],
                                  "imagery_start_seconds": info["imagery_start_seconds"]})
                print(f"Verified/exported {candidate['id']} {candidate['shared_word']}: {WINDOW_S*NATIVE_HZ} real samples/channel.", flush=True)
            except Exception as exc:
                failures.append({"id": candidate["id"], "word": candidate["shared_word"],
                                 "error_type": type(exc).__name__, "error": str(exc)})
    except Exception as exc:
        failures.append({"stage": "source_acquisition", "error_type": type(exc).__name__, "error": str(exc)})
    finally:
        write_json(evidence / "acquisition-manifest.json", acq.manifest)
        write_json(output / "extraction-status.json", {"completed": completed, "failed": failures,
                   "real_CSVs_created_this_run": len(completed), "whole_EDF_FIF_hash_verified": False})
    return 1 if failures else 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--candidates", type=Path, default=ROOT / "candidates.json")
    parser.add_argument("--output", type=Path, default=ROOT / "chinese")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--fetch", action="store_true", help="Acquire public sources; each request timeout 15 seconds")
    mode.add_argument("--offline-cache", action="store_true", help="Acquire only from already verified local byte cache")
    args = parser.parse_args()
    candidates = json.loads(args.candidates.read_text())["candidates"]
    args.output.mkdir(parents=True, exist_ok=True)
    if not args.fetch and not args.offline_cache:
        offline_plan(candidates, args.output)
        print(f"Offline plan saved. Real Chinese EEG CSVs created: 0. {args.output / 'source-location-plan.json'}")
        return 0
    return run_acquisition(candidates, args.output, args.offline_cache)


if __name__ == "__main__":
    sys.exit(main())
