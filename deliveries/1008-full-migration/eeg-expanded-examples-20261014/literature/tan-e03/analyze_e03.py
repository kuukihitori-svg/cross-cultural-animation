#!/usr/bin/env python3
"""Audit downloaded MATLAB 7.3 means and plot the preselected CZ channel."""
import csv
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "deps"))
import h5py
import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.font_manager import FontProperties

HERE = Path(__file__).resolve().parent
FILES = ["syllable-related", "body-related", "rhyme-related", "unrelated"]
CHANNEL = "CZ"  # Fixed before examining condition differences.

def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def text_field(file, ref):
    return "".join(chr(int(x)) for x in file[ref][()].ravel())

datasets = {}
audit = {
    "source_paper_doi": "10.1038/s41597-025-05671-9",
    "source_dataset_doi": "10.17605/OSF.IO/NMKE5",
    "data_level": "published participant-level condition-average ERP, not continuous raw EEG or single trials",
    "channel_selection": "CZ fixed in advance; not selected by maximum effect",
    "amplitude_unit": "microvolt",
    "amplitude_unit_source": "Primary paper Table 4 and ERP figure amplitude convention; MAT data struct contains no unit field",
    "operations": "Arithmetic mean and sample SD/SEM across 19 participant-average rows; no additional filtering, baseline correction, smoothing or statistical testing",
    "subject_identity": "MAT cell order, participant index 1..19; no individual participant names/IDs inferred",
    "specific_word_claim": "None: averages combine condition trials and are not a single 镜 trial",
    "files": {},
}
manifest = {x["name"]: x for x in json.loads((HERE / "download-manifest.json").read_text())}
for name in FILES:
    path = HERE / (name + ".mat")
    with h5py.File(path, "r") as file:
        data = file["data"]
        labels = [text_field(file, r) for r in data["label"][()].ravel()]
        time = data["time"][()].ravel()
        mark = "".join(chr(int(x)) for x in data["mark"][()].ravel())
        nsub = int(data["nSub"][()].item())
        nchans = int(data["nChans"][()].item())
        fs = float(data["Fs"][()].item())
        references = data["amp"][()].ravel()
        subject_arrays = [file[r][()] for r in references]
        assert len(subject_arrays) == nsub == 19
        assert all(a.shape == (len(time), nchans) for a in subject_arrays)
        assert nchans == 64 and len(time) == 301 and fs == 500
        assert np.array_equal(time, np.arange(-100., 502., 2.))
        channel_index = labels.index(CHANNEL)
        assert channel_index == 14
        # Actual HDF datasets are time x channel. We check shape instead of assuming
        # MATLAB/HDF axis conventions, then extract each subject independently.
        amp = np.stack(subject_arrays)
        channel_values = amp[:, :, channel_index]
        assert np.isfinite(channel_values).all()
        datasets[name] = {"time": time, "amp": amp, "channel_values": channel_values,
                          "mean": channel_values.mean(axis=0),
                          "sd": channel_values.std(axis=0, ddof=1),
                          "sem": channel_values.std(axis=0, ddof=1) / np.sqrt(nsub),
                          "mark": mark}
        audit["files"][name] = {
            "filename": path.name, "source_url": manifest[path.name]["source_url"],
            "download_http_status": manifest[path.name]["HTTP"],
            "bytes": path.stat().st_size, "sha256": sha(path),
            "sha_matches_download_manifest": sha(path) == manifest[path.name]["sha256"],
            "HDF_fields": {k: {"shape": list(v.shape), "dtype": str(v.dtype)} for k, v in data.items()},
            "nSub": nsub, "nChans": nchans, "nSamples_as_reported": int(data["nSamples"][()].item()),
            "Fs_hz": fs, "mark_decoded_from_MATLAB_char": mark,
            "channel_labels": labels, "selected_channel": CHANNEL,
            "selected_channel_zero_based_index": channel_index,
            "subject_array_dimensions_verified": [19, 301, 64],
            "dimensions": ["participant", "time", "channel"],
            "time_ms": {"first": float(time[0]), "last": float(time[-1]), "step": 2.0},
            "unit_field_present": False,
            "cz_subject_value_min": float(channel_values.min()),
            "cz_subject_value_max": float(channel_values.max()),
        }

assert all(v["sha_matches_download_manifest"] for v in audit["files"].values())
duplicate = np.array_equal(datasets["body-related"]["amp"], datasets["rhyme-related"]["amp"])
audit["rhyme_file_issue"] = {
    "body_and_rhyme_all_19_by_301_by_64_amp_values_exactly_equal": bool(duplicate),
    "maximum_absolute_amp_difference": float(np.max(np.abs(datasets["body-related"]["amp"] - datasets["rhyme-related"]["amp"]))),
    "body_mark": datasets["body-related"]["mark"],
    "rhyme_mark": datasets["rhyme-related"]["mark"],
    "rhyme_expected_folder_name_from_OSF_listing": "con23_63_83_rhyme-related",
    "plot_action": "Exclude the unconfirmed rhyme-labelled file from condition-effect interpretation; retain original file and CSV values",
    "conclusion": "Published download filenames are distinct, but the rhyme-labelled file has body-condition markers and identical numerical arrays. A fourth independent rhyme curve is not established.",
}
subject_listing = HERE.parent / "tan-list-e03-rhyme-subjects.json"
if subject_listing.exists():
    subject_items = json.loads(subject_listing.read_text())["data"]
    subject_names = [x["attributes"]["name"] for x in subject_items]
    audit["rhyme_file_issue"]["underlying_rhyme_directory_listing"] = {
        "local_evidence_file": subject_listing.name,
        "sha256": sha(subject_listing),
        "file_count": len(subject_names),
        "all_subject_files_contain_body_marker_con22_62_82": all("con22_62_82" in x for x in subject_names),
        "actual_filenames": subject_names,
        "file_payloads_downloaded_here": False,
    }
assert duplicate  # This downloaded release's known source issue must stay explicit.

with (HERE / "cz-participant-values.csv").open("w", newline="", encoding="utf-8") as out:
    w = csv.writer(out)
    w.writerow(["source_filename", "MAT_mark", "participant_cell_index_1based", "time_ms", "CZ_uV"])
    for name, d in datasets.items():
        for s, vals in enumerate(d["channel_values"], 1):
            for t, val in zip(d["time"], vals):
                w.writerow([name + ".mat", d["mark"], s, float(t), format(float(val), ".17g")])

with (HERE / "cz-condition-means.csv").open("w", newline="", encoding="utf-8") as out:
    w = csv.writer(out)
    w.writerow(["source_filename", "MAT_mark", "verified_condition", "time_ms", "participants", "mean_uV", "SD_uV", "SEM_uV"])
    for name, d in datasets.items():
        status = "unconfirmed_rhyme_file_duplicates_body" if name == "rhyme-related" else name
        for i, t in enumerate(d["time"]):
            w.writerow([name + ".mat", d["mark"], status, float(t), 19,
                        format(float(d["mean"][i]), ".17g"),
                        format(float(d["sd"][i]), ".17g"),
                        format(float(d["sem"][i]), ".17g")])

# Verify CSV round-trip and calculate means independently from the saved 19-row values.
roundtrip = {name: np.zeros((19, 301)) for name in FILES}
with (HERE / "cz-participant-values.csv").open(newline="", encoding="utf-8") as inp:
    for row in csv.DictReader(inp):
        name = row["source_filename"][:-4]
        s = int(row["participant_cell_index_1based"]) - 1
        ti = int((float(row["time_ms"]) + 100) / 2)
        roundtrip[name][s, ti] = float(row["CZ_uV"])
errors = {}
for name in FILES:
    assert np.array_equal(roundtrip[name], datasets[name]["channel_values"])
    independently_summed = np.array([sum(float(v) for v in roundtrip[name][:, i]) / 19 for i in range(301)])
    errors[name] = float(np.max(np.abs(independently_summed - datasets[name]["mean"])))
    assert errors[name] < 1e-13
audit["numerical_verification"] = {
    "participant_csv_roundtrip_exact": True,
    "participant_rows": 4 * 19 * 301,
    "condition_mean_rows": 4 * 301,
    "independent_arithmetic_mean_max_abs_error_uV": errors,
    "statistical_significance_test_performed": False,
}

font = FontProperties(fname="/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc")
matplotlib.rcParams["font.family"] = font.get_name()
matplotlib.rcParams["axes.unicode_minus"] = False
fig, ax = plt.subplots(figsize=(11.5, 7.5))
fig.subplots_adjust(left=.10, right=.98, bottom=.22, top=.83)
colors = {"syllable-related": "#1772b9", "body-related": "#d36a22", "unrelated": "#304a3e"}
display_names = {"syllable-related": "音节相关", "body-related": "声母＋元音相关", "unrelated": "无关"}
for name in ["syllable-related", "body-related", "unrelated"]:
    d = datasets[name]
    ax.plot(d["time"], d["mean"], label=display_names[name], color=colors[name], lw=2)
    ax.fill_between(d["time"], d["mean"]-d["sem"], d["mean"]+d["sem"], color=colors[name], alpha=.12, linewidth=0)
ax.axvline(0, color="#626b72", linestyle=":", lw=1)
ax.axhline(0, color="#b4b8bb", lw=.8)
ax.set_xlim(-100, 500)
ax.invert_yaxis()
ax.set_xlabel("相对于图片出现的时间（毫秒）", labelpad=12)
ax.set_ylabel("Cz 振幅（微伏；负向朝上）", labelpad=12)
ax.set_title("中文看图命名：Cz 三种已核实条件的 ERP\n19 人条件平均；阴影为均值标准误（SEM），仅作描述", fontsize=15, pad=20)
ax.legend(loc="upper right", frameon=False)
ax.spines[["top", "right"]].set_visible(False)
ax.grid(axis="x", color="#dddddd", lw=.5)
fig.text(.10, .043, "来源：Tan 与 Zhang（2025），OSF NMKE5，已发布的条件平均数据；未追加滤波或基线修正。\n标为“韵部相关”的 MAT 与声母＋元音条件的标记及全部振幅相同，未作为第四条曲线展示。\n本图未进行显著性检验；微伏单位依据原论文，MAT 本身无单位字段。", fontsize=9, color="#444444", linespacing=1.7)
fig.savefig(HERE / "cz-verified-conditions.png", dpi=180, bbox_inches="tight")
fig.savefig(HERE / "cz-verified-conditions.svg", bbox_inches="tight")
plt.close(fig)

audit["outputs"] = {p.name: {"bytes": p.stat().st_size, "sha256": sha(p)} for p in [
    HERE / "cz-participant-values.csv", HERE / "cz-condition-means.csv",
    HERE / "cz-verified-conditions.png", HERE / "cz-verified-conditions.svg", Path(__file__).resolve()
]}
(HERE / "field-and-numeric-audit.json").write_text(json.dumps(audit, ensure_ascii=False, indent=2), encoding="utf-8")
print(json.dumps({"status": "completed_with_source_rhyme_duplication_disclosed", "mean_rows": 1204,
                  "participant_rows": 22876, "plot_verified_distinct_conditions": 3,
                  "max_independent_mean_error_uV": max(errors.values())}, indent=2))
