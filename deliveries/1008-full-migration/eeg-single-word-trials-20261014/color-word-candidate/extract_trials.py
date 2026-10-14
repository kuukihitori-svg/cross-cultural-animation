#!/usr/bin/env python3
"""Extract actual, author-defined ds007591 covert single-word trial windows.

Not a Japanese/Chinese language comparison: published labels are English words.
TRIGGER/BIDS timestamps are preserved, but author packet-aligned pre-trigger
analysis-window timing is used instead of assuming onset+duration.
"""
from __future__ import annotations

import csv
import hashlib
import json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent
os.environ.setdefault("MPLCONFIGDIR", str(ROOT / "cache/matplotlib"))
os.environ.setdefault("XDG_CACHE_HOME", str(ROOT / "cache"))
(ROOT / "cache/matplotlib").mkdir(parents=True, exist_ok=True)

import numpy as np


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        while block := source.read(1024 * 1024):
            digest.update(block)
    return digest.hexdigest()


def load_edf(path: Path):
    """EDF-C int16 -> native physical units with original header calibration."""
    with path.open("rb") as source:
        fixed = source.read(256)
        signals = int(fixed[252:256])
        header = source.read(signals * 256)
    position = 0
    fields = {}
    for name, width in [
        ("label", 16), ("transducer", 80), ("unit", 8),
        ("physical_min", 8), ("physical_max", 8), ("digital_min", 8),
        ("digital_max", 8), ("prefilter", 80), ("samples_per_record", 8),
        ("reserved", 32),
    ]:
        fields[name] = [
            header[position + index * width:position + (index + 1) * width]
            .decode("ascii").strip()
            for index in range(signals)
        ]
        position += signals * width
    record_seconds = float(fixed[244:252])
    samples_per_record = np.array(fields["samples_per_record"], dtype=int)
    samples_offsets = np.r_[0, np.cumsum(samples_per_record)]
    records = int(fixed[236:244])
    header_bytes = int(fixed[184:192])
    assert path.stat().st_size == header_bytes + records * int(samples_per_record.sum()) * 2
    mapped = np.memmap(path, dtype="<i2", mode="r", offset=header_bytes,
                       shape=(records, int(samples_per_record.sum())))
    data_indices = [i for i, name in enumerate(fields["label"])
                    if name != "EDF Annotations"]
    assert len(data_indices) == 139
    assert all(samples_per_record[index] / record_seconds == 256 for index in data_indices)
    digital = np.stack([
        np.asarray(mapped[:, samples_offsets[i]:samples_offsets[i + 1]])
        .reshape(-1) for i in data_indices
    ])
    pmin = np.array(fields["physical_min"], dtype=float)[data_indices, None]
    pmax = np.array(fields["physical_max"], dtype=float)[data_indices, None]
    dmin = np.array(fields["digital_min"], dtype=float)[data_indices, None]
    dmax = np.array(fields["digital_max"], dtype=float)[data_indices, None]
    physical = (digital.astype(np.float64) - dmin) * ((pmax - pmin) / (dmax - dmin)) + pmin
    labels = [fields["label"][index] for index in data_indices]
    units = [fields["unit"][index] for index in data_indices]
    assert all(unit == "uV" for unit in units[:128])
    return digital, physical, labels, units, fields


def main():
    source_dir = ROOT / "source/sub-1/ses-20230529/eeg"
    stem = "sub-1_ses-20230529_task-covert_acq-calibration_run-01"
    edf_path = source_dir / f"{stem}_eeg.edf"
    events_path = source_dir / f"{stem}_events.tsv"
    channels_path = source_dir / f"{stem}_channels.tsv"
    expected_sha = "6636c862212b5fe74bb1c394c3ce899d4bf82764ae86b2f0d084e7ee888864fc"
    assert sha256(edf_path) == expected_sha, "Source EDF differs from published annex hash"
    digital, physical, labels, units, header = load_edf(edf_path)
    with events_path.open(newline="") as source:
        events = list(csv.DictReader(source, delimiter="\t"))
    with channels_path.open(newline="") as source:
        channel_metadata = list(csv.DictReader(source, delimiter="\t"))
    assert [row["name"] for row in channel_metadata] == labels
    assert all(row["task_condition"] == "covert" for row in events)
    fs = 256
    trigger = physical[labels.index("TRIGGER")]
    onsets = np.flatnonzero(np.diff(trigger) > .5) + 1
    assert len(onsets) == len(events) == 100
    event_samples = np.array([float(row["onset"]) * fs for row in events])
    assert np.array_equal(onsets, event_samples)
    selected = []
    for word in ["green", "magenta", "orange", "violet", "yellow"]:
        selected.extend([index for index, row in enumerate(events)
                         if row["trial_type"] == word][:2])
    output_dir = ROOT / "extracted"
    output_dir.mkdir(exist_ok=True)
    manifest = {
        "dataset": "ds007591", "dataset_doi": "10.18112/openneuro.ds007591.v1.0.3",
        "source_repository_commit": json.loads((ROOT / "provenance.json").read_text())["data_repository_commit"],
        "author_code_commit": json.loads((ROOT / "provenance.json").read_text())["author_code_commit"],
        "condition": "covert", "subject": "sub-1", "session": "ses-20230529",
        "acquisition": "calibration", "run": "01", "sampling_frequency_hz": fs,
        "eeg_channel_count": 128, "all_signal_channel_count": 139,
        "japanese_lexeme_verified": False,
        "language_claim": "The public metadata explicitly labels English words. Actual Japanese spoken/imagined forms are not verified.",
        "matched_chinese_japanese_word_pair": False,
        "timing_method": {
            "source": "Author extract_epochs_from_trigger, then DatasetUHD.parse_npy_files tail window",
            "trigger_type": "actual EDF TRIGGER rising edge; exactly equals published BIDS onset",
            "author_full_epoch_start_sample_zero_based": "(trigger_sample // 8 - 359) * 8",
            "author_full_epoch_samples": 2880,
            "author_full_epoch_duration_seconds": 11.25,
            "analysis_start_sample_zero_based": "author_full_epoch_start + 2880 - 1600",
            "analysis_samples": 1600, "analysis_duration_seconds": 6.25,
            "analysis_window_half_open": True,
            "repetitions_per_trial": 5, "nominal_seconds_per_repetition": 1.25,
            "individual_repetition_onsets_measured": False,
            "mental_speech_onset_measured": False,
            "published_bids_onset_used_as_analysis_start": False,
            "author_code_comment_inconsistency": "constants.py describes 2880 samples as 6.25s; 2880/256=11.25s. Numeric code is followed.",
            "limitations": "These are the author's decoding analysis windows, not independent observed mental onsets. Do not call five nominal 1.25s splits five independent trials. Do not cut onset to onset+6.25s: it conflicts with author's extraction code.",
        },
        "units": {
            "csv": "uV from original EDF calibrated physical values",
            "npz_eeg_volts": "V; EDF native uV multiplied by 1e-6",
            "digital": "original EDF int16 encoding, not ADC microvolts",
            "preamp_gain": 10,
            "gain_correction_applied": False,
            "preprocessing_applied": [],
            "note": "Preserves distributed raw calibration and DC offset. No baseline removal, filtering, CAR, resampling, artifact removal or preamp divide-by-ten. Auxiliary channels retain native EDF units; TRIGGER is unitless.",
        },
        "sources": {
            "edf": {"path": str(edf_path.relative_to(ROOT)), "bytes": edf_path.stat().st_size,
                    "sha256": expected_sha,
                    "download_url": f"https://s3.amazonaws.com/openneuro.org/ds007591/sub-1/ses-20230529/eeg/{stem}_eeg.edf"},
            "events": {"path": str(events_path.relative_to(ROOT)), "sha256": sha256(events_path)},
            "channels": {"path": str(channels_path.relative_to(ROOT)), "sha256": sha256(channels_path)},
        },
        "channels": channel_metadata,
        "trials": [],
    }
    for event_index in selected:
        event = events[event_index]
        onset = int(onsets[event_index])
        full_start = (onset // 8 - 359) * 8
        start = full_start + 2880 - 1600
        stop = start + 1600
        assert start >= 0 and stop <= physical.shape[1]
        native = physical[:, start:stop]
        encoded = digital[:, start:stop]
        eeg_volts = native[:128] * 1e-6
        csv_path = output_dir / f"trial-{event_index:03d}_{event['trial_type']}_eeg-uV.csv"
        with csv_path.open("w", newline="") as destination:
            writer = csv.writer(destination)
            writer.writerow(["sample_index_zero_based", "recording_time_s", "analysis_relative_time_s"]
                            + [f"{name}_uV" for name in labels[:128]])
            for index in range(1600):
                writer.writerow([start + index, f"{(start+index)/fs:.17g}", f"{index/fs:.17g}"]
                                + [f"{value:.17g}" for value in native[:128, index]])
        npz_path = csv_path.with_name(csv_path.name.replace("_eeg-uV.csv", "_lossless.npz"))
        np.savez_compressed(npz_path, eeg_volts=eeg_volts,
                            all_channels_native_physical=native,
                            all_channels_digital_int16=encoded,
                            channel_names=np.array(labels), native_physical_units=np.array(units),
                            absolute_sample_indices=np.arange(start, stop), sampling_frequency_hz=fs)
        # Exact Python float roundtrip for CSV and lossless NumPy arrays.
        with csv_path.open(newline="") as check:
            rows = list(csv.reader(check))[1:]
        csv_array = np.array([[float(value) for value in row[3:]] for row in rows]).T
        assert np.array_equal(csv_array, native[:128])
        with np.load(npz_path) as check:
            assert np.array_equal(check["all_channels_digital_int16"], encoded)
            assert np.array_equal(check["eeg_volts"], eeg_volts)
        item = {
            "trial_id": f"trial-{event_index:03d}_{event['trial_type']}",
            "event_row_zero_based": event_index, "event_tsv_line_one_based": event_index + 2,
            "published_event": event,
            "actual_word_label": event["trial_type"],
            "japanese_lexeme_verified": False,
            "trigger_sample_zero_based": onset, "trigger_time_seconds": onset / fs,
            "author_full_epoch_start_sample_zero_based": full_start,
            "analysis_start_sample_zero_based": start,
            "analysis_stop_sample_exclusive": stop,
            "analysis_start_seconds": start / fs, "analysis_stop_seconds_exclusive": stop / fs,
            "last_sample_seconds": (stop - 1) / fs,
            "sample_count": 1600, "duration_seconds": 6.25,
            "trigger_offset_from_analysis_start_seconds": (onset - start) / fs,
            "csv": {"path": str(csv_path.relative_to(ROOT)), "sha256": sha256(csv_path),
                    "bytes": csv_path.stat().st_size},
            "npz": {"path": str(npz_path.relative_to(ROOT)), "sha256": sha256(npz_path),
                    "bytes": npz_path.stat().st_size},
            "csv_roundtrip_exact": True, "npz_roundtrip_exact": True,
        }
        manifest["trials"].append(item)
        print(item["trial_id"], f"{start/fs:.8f} - {stop/fs:.8f}", "trigger", onset / fs)
    (ROOT / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2))
    with (ROOT / "trial_windows.csv").open("w", newline="") as destination:
        keys = ["trial_id", "actual_word_label", "event_row_zero_based", "trigger_time_seconds",
                "analysis_start_seconds", "analysis_stop_seconds_exclusive",
                "analysis_start_sample_zero_based", "analysis_stop_sample_exclusive", "sample_count"]
        writer = csv.DictWriter(destination, fieldnames=keys, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(manifest["trials"])
    print("complete", len(manifest["trials"]), "trials;", len(manifest["trials"]) * 1600 * 128,
          "EEG sample values; no Chinese/Japanese pair claim")


if __name__ == "__main__":
    main()
