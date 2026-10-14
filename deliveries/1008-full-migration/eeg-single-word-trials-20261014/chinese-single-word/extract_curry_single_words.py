"""Extract exact original Curry samples using PUBLIC V4 HTTP byte ranges.

No sentence splitting, ASR alignment, baseline correction, filtering or resampling.
Numeric event types are verified by the original Curry TRIGGER channel. Word
labels are separately marked as code-derived, not an author-provided trial log.
"""
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
import csv
import hashlib
import json
import re
import urllib.request
import numpy as np

BASE = Path(__file__).resolve().parent
SOURCE = BASE / "source"
OUT = BASE / "extracted"
RANGES = SOURCE / "curry-ranges"
OUT.mkdir(exist_ok=True)
RANGES.mkdir(exist_ok=True)
URL = "https://china.scidb.cn/download?fileId=6d3f22d2dae2febb0f386735f70ff0d7"
EXPECTED_SOURCE_BYTES = 403078000
SFREQ = 1000
NCHAN = 65
N_EEG = 64
BYTES_PER_SAMPLE = NCHAN * 4

# Official downloaded code calls dir('*.png'), then indexes that returned list.
# This mapping is conditional on normal MATLAB lexical filename ordering.
# It is intentionally separate from the known numeric event code.
IMAGE_WORDS = {"1.png": "要", "2.png": "吃", "3.png": "喝", "4.png": "好",
               "5.png": "不", "6.png": "痛", "7.png": "帮", "8.png": "冷",
               "9.png": "热", "10.png": "医"}
FILENAME_ORDER = sorted(IMAGE_WORDS)
CODE_LABELS = {i + 1: IMAGE_WORDS[f] for i, f in enumerate(FILENAME_ORDER)}
CODE_IMAGES = {i + 1: f for i, f in enumerate(FILENAME_ORDER)}


def digest(path, algorithm="sha256"):
    h = hashlib.new(algorithm)
    with path.open("rb") as f:
        while b := f.read(1048576):
            h.update(b)
    return h.hexdigest()


def load_curry_events():
    text = (SOURCE / "S01.cdt.ceo").read_text(encoding="utf-8-sig")
    part = text.split("NUMBER_LIST START_LIST")[1].split("NUMBER_LIST END_LIST")[0]
    rows = []
    for line in part.splitlines():
        fields = line.split()
        if len(fields) >= 3 and fields[0].isdigit():
            rows.append({"sample": int(fields[0]), "event_type": int(fields[2]),
                         "curry_trial_1based": len(rows) + 1})
    assert len(rows) == 750
    assert all(sum(x["event_type"] == typ for x in rows) == 75 for typ in range(1, 11))
    return rows


def fetch_trial(row):
    sample = row["sample"]
    # Eight samples before the recorded event allow direct verification of its
    # rising edge; extraction itself starts at the verified event sample.
    first = sample - 8
    stop = sample + 1000
    bfirst = first * BYTES_PER_SAMPLE
    blast = stop * BYTES_PER_SAMPLE - 1
    dest = RANGES / f"trial{row['curry_trial_1based']:04d}_type{row['event_type']:02d}.bin"
    expected = (stop - first) * BYTES_PER_SAMPLE
    content_range = f"bytes {bfirst}-{blast}/{EXPECTED_SOURCE_BYTES}"
    if not dest.exists():
        req = urllib.request.Request(URL, headers={"Range": f"bytes={bfirst}-{blast}"})
        with urllib.request.urlopen(req, timeout=45) as response:
            assert response.status == 206, f"Range not respected: {response.status}"
            assert response.headers.get("Content-Range") == content_range
            data = response.read(expected + 1)
        assert len(data) == expected
        dest.write_bytes(data)
    assert dest.stat().st_size == expected
    raw = np.fromfile(dest, dtype="<f4").reshape(1008, NCHAN)
    # Original TRIGGER has high-byte baseline 0xFF00. Do not substitute MNE's
    # synthesized GDF stimulus channel, which is generated from annotations.
    trigger_int = np.rint(raw[:, 64]).astype(np.int64)
    assert np.array_equal(trigger_int.astype(np.float32), raw[:, 64])
    trigger_codes = trigger_int & 0xFF
    assert np.all(trigger_codes[:8] == 0), row
    assert trigger_codes[8] == row["event_type"], row
    assert trigger_codes[7] != trigger_codes[8], row
    native = raw[8:, :64].T.copy()
    assert native.shape == (64, 1000) and np.all(np.isfinite(native))
    info = dict(row, native_start_sample_0based=sample,
                native_stop_sample_exclusive_0based=sample + 1000,
                source_onset_s=sample / SFREQ, duration_s=1,
                sample_count=1000, source_range_first_sample_0based=first,
                source_range_stop_sample_exclusive_0based=stop,
                range_header=f"bytes={bfirst}-{blast}",
                server_content_range=content_range, range_bytes=expected,
                range_sha256=digest(dest), range_file=str(dest.relative_to(BASE)),
                source_url=URL,
                code_derived_word=CODE_LABELS[row["event_type"]],
                code_derived_stimulus_filename=CODE_IMAGES[row["event_type"]],
                label_status="code-derived; no author trial-to-filename log available",
                timing_verified_by="original Curry TRIGGER rising edge; CEO recorded sample",
                trigger_before=int(trigger_int[7]), trigger_at_onset=int(trigger_int[8]),
                trigger_code_at_onset=int(trigger_codes[8]))
    return info, native


def main():
    events = load_curry_events()
    selected = []
    for typ in range(1, 11):
        for repeat, row in enumerate([x for x in events if x["event_type"] == typ][:3], 1):
            selected.append(dict(row, class_repeat_1based=repeat))
    results = list(ThreadPoolExecutor(6).map(fetch_trial, selected))
    manifest = [x[0] for x in results]
    data_uV = np.stack([x[1] for x in results])
    channels = list(csv.DictReader((SOURCE / "channels.tsv").open(), delimiter="\t"))
    names = [x["name"] for x in channels[:64]]
    assert len(names) == 64 and channels[64]["name"] == "TRIGGER"
    times = np.arange(1000, dtype=np.float64) / SFREQ
    npz = OUT / "TMPSD_V4_S01_30_single_word_trials_raw.npz"
    np.savez_compressed(npz, data_uV=data_uV, data_V=data_uV.astype(np.float64) * 1e-6,
                        times_s=times, channel_names=np.array(names),
                        numeric_event_types=np.array([x["event_type"] for x in manifest]),
                        native_start_samples_0based=np.array([x["sample"] for x in manifest]),
                        code_derived_words=np.array([x["code_derived_word"] for x in manifest]),
                        source_stimulus_filenames=np.array([x["code_derived_stimulus_filename"] for x in manifest]),
                        source_original_unit=np.array("uV"), sfreq=np.array(SFREQ))
    # CSVs retain enough digits for exact float32 source-value round trips.
    for index, trial in enumerate(manifest):
        stem = f"type{trial['event_type']:02d}_trial{trial['curry_trial_1based']:04d}"
        csv_path = OUT / (stem + "_FZ_C3_C4.csv")
        cols = [names.index(n) for n in ["FZ", "C3", "C4"]]
        with csv_path.open("w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow(["relative_time_s", "source_time_s", "native_sample_0based", "FZ_uV", "C3_uV", "C4_uV"])
            for j in range(1000):
                writer.writerow([f"{j/1000:.3f}", f"{(trial['sample']+j)/1000:.3f}", trial["sample"] + j,
                                 *(format(float(data_uV[index, c, j]), ".9g") for c in cols)])
        trial["csv_file"] = csv_path.name
        trial["csv_sha256"] = digest(csv_path)
    meta = {
        "dataset_doi": "10.57760/sciencedb.24416", "paper_doi": "10.1038/s41597-025-06213-z",
        "version": "V4", "subject": "S01", "mode": "imagined speech",
        "access": "PUBLIC", "license": "CC BY 4.0",
        "metadata_evidence": "details_v4-content.json; versions-summary.json",
        "source_recording": "original Curry CDT, not the quantized GDF export",
        "source_cdt_bytes": EXPECTED_SOURCE_BYTES,
        "source_cdt_complete_md5_published": "98773e00d42527bd67778f67977c9169",
        "source_cdt_complete_file_downloaded": False,
        "source_cdt_download_scope": "30 exact HTTP206 ranges, all bytes retained with per-range SHA256",
        "dtype": "little-endian float32, sample-interleaved 65 channels",
        "unit_basis": "S01.cdt.dpo: DataUnit=uV, CommonScale=1, CommonOffset=0",
        "n_trials": 30, "n_channels": 64, "n_samples_per_trial": 1000, "sfreq": 1000,
        "sample_selection": "first three CEO trials of each numeric event type 1..10",
        "processing": "none; source float32 samples retained exactly in data_uV",
        "epoch_interval": "[recorded TTL event sample, recorded TTL event sample + 1000 samples)",
        "mental_onset_limitation": "TTL marks prompted trial, not a measured precise onset of private inner speech; timing includes cue processing",
        "stage_basis": "imaginedspeech.m a_time=1; instruction3.tif says begin Imagined Speech when prompt appears",
        "source_filename_order": FILENAME_ORDER,
        "label_basis": "manual inspection of public stimulus images + supplied MATLAB dir('*.png') lexical order and direct numeric index",
        "label_limitation": "No author-provided filename-to-trial log is available; keep numeric event code separate and mark word labels as code-derived",
        "version_difference": "V4 images show 要吃喝好不痛帮冷热医; paper/current V7 table differs (我你吃喝好不冷热左右)",
        "npz_file": npz.name, "npz_sha256": digest(npz),
        "trials": manifest,
    }
    (OUT / "manifest.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2))
    print(json.dumps({"n_trials": 30, "shape": list(data_uV.shape), "output": str(npz),
                      "manifest": str(OUT / 'manifest.json'), "word_label_status": meta["label_limitation"]}, ensure_ascii=False))


if __name__ == "__main__":
    main()
