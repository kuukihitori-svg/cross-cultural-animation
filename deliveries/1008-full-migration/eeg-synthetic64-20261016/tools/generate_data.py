"""Generate transparently synthetic, sensor-level 64-channel EEG illustrations."""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import hashlib
import json
import os
from pathlib import Path
import shutil

import numpy as np
from scipy import signal
import mne
import edfio

SEED = 2026101601
SFREQ = 256
REPEATS = 8
SLUGS = ["sea", "mountain", "water", "fire", "sky", "rain", "flower", "moon", "snow", "stone"]
ROMAJI = ["umi", "yama", "mizu", "hi", "sora", "ame", "hana", "tsuki", "yuki", "ishi"]
LABEL = "合成模拟 / SYNTHETIC — 非实测；条件差异为模型设定"


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def colored(rng, n, n_times, beta=1.3):
    """Independent unit-SD colored processes, not recorded EEG."""
    f = np.fft.rfftfreq(n_times, 1 / SFREQ)
    amp = np.maximum(f, 0.25) ** (-beta / 2)
    amp[0] = 0
    z = rng.normal(size=(n, len(f))) + 1j * rng.normal(size=(n, len(f)))
    y = np.fft.irfft(z * amp, n=n_times, axis=-1)
    return y / np.std(y, axis=-1, keepdims=True)


def gaussian(t, mean, width):
    return np.exp(-0.5 * ((t - mean) / width) ** 2)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", type=Path, required=True)
    ap.add_argument("--research", type=Path, required=True)
    args = ap.parse_args()
    root = args.root.resolve()
    root.mkdir(parents=True, exist_ok=True)
    for sub in ["data/csv", "data/edf", "figures", "previews/words", "research", "verification", "tools"]:
        (root / sub).mkdir(parents=True, exist_ok=True)
    lexical = json.loads((args.research / "word-review.json").read_text())
    assert [w["glyph"] for w in lexical["words"]] == list("海山水火空雨花月雪石")
    for name in ["word-review.json", "reference-summary.json", "montage-sources.json", "biosemi64.txt"]:
        p = args.research / name
        if p.exists() and p.resolve() != (root / "research" / name).resolve():
            shutil.copy2(p, root / "research" / name)

    mne.set_log_level("ERROR")
    montage = mne.channels.make_standard_montage("biosemi64")
    names = montage.ch_names
    info = mne.create_info(names, SFREQ, ch_types="eeg")
    info.set_montage(montage)
    coords = np.array([ch["loc"][:3] for ch in info["chs"]])
    assert len(names) == len(set(names)) == 64
    # Fit the template sphere solely to express smooth scalp mixing in one frame.
    sphere_fit = np.linalg.lstsq(np.c_[2 * coords, np.ones(64)], np.sum(coords**2, axis=1), rcond=None)[0]
    center = sphere_fit[:3]
    unit = coords - center
    unit /= np.linalg.norm(unit, axis=1, keepdims=True)

    def scalp_map(name, width=0.63):
        direction = unit[names.index(name)]
        angle = np.arccos(np.clip(unit @ direction, -1, 1))
        topography = np.exp(-0.5 * (angle / width) ** 2)
        topography -= topography.mean()
        return topography / np.sqrt(np.mean(topography**2))

    centers = ["Fp1", "Fp2", "F3", "F4", "F7", "F8", "FC5", "FC6",
               "C3", "C4", "T7", "T8", "CP5", "CP6", "P3", "P4",
               "P7", "P8", "O1", "O2", "AFz", "Cz", "Pz", "Oz"]
    background_maps = np.stack([scalp_map(n) for n in centers], axis=1)
    semantic_maps = np.stack([scalp_map(n) for n in ["CP5", "CP6", "Pz", "Fz"]], axis=1)
    task_left = 0.8 * scalp_map("FC5") + 0.5 * scalp_map("T7")
    task_right = 0.8 * scalp_map("FC6") + 0.5 * scalp_map("T8")
    posterior = scalp_map("Oz")
    central = scalp_map("Cz")
    times = np.arange(-SFREQ, 4 * SFREQ) / SFREQ
    padded_times = np.arange(-3 * SFREQ, 6 * SFREQ) / SFREQ
    crop = slice(2 * SFREQ, 7 * SFREQ)
    baseline = times < 0
    sos = signal.butter(3, [0.5, 45], btype="bandpass", fs=SFREQ, output="sos")

    # Engineering choices only: no published word-specific EEG templates exist here.
    params = []
    for wi, w in enumerate(lexical["words"]):
        rng = np.random.default_rng(np.random.SeedSequence([SEED, wi, 101]))
        sign = 1 if wi in [0, 2, 4, 7, 9] else -1
        length = float(rng.uniform(0.85, 1.15))
        difference = sign * float(rng.uniform(0.10, 0.22))
        entry = {
            "word_id": f"{wi+1:02}",
            "shared_word_component_latency_s": float(rng.uniform(0.52, 0.78)),
            "shared_word_component_width_s": float(rng.uniform(0.23, 0.38)),
            "shared_word_mixing_weights": rng.normal(size=4).round(6).tolist(),
            "alpha_hz": float(rng.uniform(9, 11)),
            "theta_hz": float(rng.uniform(5, 7)),
            "beta_hz": float(rng.uniform(18, 23)),
            "conditions": [
                {"name": "zh", "symbolic_units": 1, "envelope_duration_s": length - difference,
                 "envelope_onset_s": 0.38 + sign * 0.035, "mix_variant": -sign * 0.20},
                {"name": "ja", "symbolic_units": w["japanese_mora_count"],
                 "envelope_duration_s": length + difference,
                 "envelope_onset_s": 0.38 - sign * 0.035, "mix_variant": sign * 0.20},
            ],
            "status": "ARBITRARY_SIMULATION_PARAMETERS_NOT_EMPIRICAL_LANGUAGE_EFFECTS",
        }
        params.append(entry)

    def epoch(wi, ci, ri, *, null=False):
        rng = np.random.default_rng(np.random.SeedSequence([SEED, wi, ci, ri, 800 if null else 0]))
        p = params[wi]
        c = p["conditions"][0 if null else ci]
        t = padded_times
        n = len(t)
        latent = colored(rng, len(centers), n)
        background = background_maps @ latent / np.sqrt(len(centers)) * 5.2
        sensor_noise = colored(rng, 64, n, beta=0.35) * 1.35
        alpha = np.sin(2 * np.pi * p["alpha_hz"] * t + rng.uniform(0, 2*np.pi))
        alpha *= 1 - 0.30 * gaussian(t, 1.0, 0.60)
        x = background + sensor_noise + posterior[:, None] * alpha * 3.0
        cue = -gaussian(t, 0.18, 0.065) + 0.7 * gaussian(t, 0.31, 0.09)
        x += central[:, None] * cue * float(rng.uniform(1.6, 2.8))
        weights = np.asarray(p["shared_word_mixing_weights"])
        common_map = semantic_maps @ weights
        common_map /= np.sqrt(np.mean(common_map**2))
        latency = p["shared_word_component_latency_s"] + rng.normal(0, 0.025)
        common = -gaussian(t, latency, p["shared_word_component_width_s"])
        common += 0.7 * gaussian(t, latency + 0.48, 0.28)
        x += common_map[:, None] * common * float(rng.uniform(2.1, 3.4))
        onset = c["envelope_onset_s"] + rng.normal(0, 0.05)
        duration = max(0.50, c["envelope_duration_s"] + rng.normal(0, 0.07))
        units = c["symbolic_units"]
        centers_t = onset + np.linspace(0.20, 0.80, units) * duration if units > 1 else [onset + duration*0.5]
        envelope = sum(gaussian(t, float(cen), duration / (2.8 * units)) for cen in centers_t)
        # Normalize the artificial envelope energy: two morae need not mean larger EEG.
        envelope /= max(np.sqrt(np.mean(envelope**2)), 1e-12)
        envelope *= 0.40
        theta_phase, beta_phase = rng.uniform(0, 2*np.pi, 2)
        carrier = np.sin(2*np.pi*p["theta_hz"]*t + theta_phase)
        carrier += 0.42 * np.sin(2*np.pi*p["beta_hz"]*t + beta_phase)
        task_map = task_left + (0.45 + c["mix_variant"]) * task_right
        task_map -= task_map.mean()
        task_map /= np.sqrt(np.mean(task_map**2))
        x += task_map[:, None] * envelope * carrier * float(rng.uniform(2.5, 3.5))
        x = signal.sosfiltfilt(sos, x, axis=-1)[:, crop]
        x -= x.mean(axis=0, keepdims=True)      # One reference across all 64 sensors.
        x -= x[:, baseline].mean(axis=1, keepdims=True)
        return x

    data = np.empty((10, 2, REPEATS, 64, len(times)), dtype=np.float64)
    for wi in range(10):
        for ci in range(2):
            for ri in range(REPEATS):
                data[wi, ci, ri] = epoch(wi, ci, ri)
    # A single shared gain sets an illustrative centered scalp scale for every condition.
    scale = 6.5 / np.median(np.std(data, axis=-1))
    data = (data * scale).astype(np.float32)
    null = np.stack([epoch(0, ci, 0, null=True) for ci in range(2)]) * scale
    np.savez_compressed(root / "data/synthetic_10words_64ch.npz", data_uV=data,
                        times_s=times, channel_names=np.array(names), coords_m=coords,
                        condition_names=np.array(["zh", "ja"]), hanzi=np.array(list("海山水火空雨花月雪石")),
                        synthetic=np.array(True), seed=np.array(SEED))
    np.savez_compressed(root / "data/null_same_process_two_draws.npz",
                        data_uV=null.astype(np.float32), times_s=times,
                        channel_names=np.array(names), synthetic=np.array(True))
    with (root / "data/channels.tsv").open("w", encoding="utf-8", newline="") as f:
        wr = csv.writer(f, delimiter="\t")
        wr.writerow(["name", "type", "units", "reference", "x_m", "y_m", "z_m", "coordinate_frame", "status"])
        for name, xyz in zip(names, coords):
            wr.writerow([name, "EEG", "uV", "virtual common average of all 64", *xyz, "head", "SYNTHETIC"])
    words = []
    records = []
    for wi, w in enumerate(lexical["words"]):
        stem = f"{wi+1:02}-{SLUGS[wi]}"
        files = {}
        for ci, lang in enumerate(["zh", "ja"]):
            csv_rel = f"data/csv/{stem}-{lang}-trial01-SYNTHETIC.csv"
            edf_rel = f"data/edf/{stem}-{lang}-trial01-SYNTHETIC.edf"
            with (root / csv_rel).open("w", encoding="utf-8-sig", newline="") as f:
                wr = csv.writer(f)
                wr.writerow(["time_from_task_onset_s", *[n + "_uV" for n in names]])
                for ti, tt in enumerate(times):
                    wr.writerow([f"{tt:.8f}", *[f"{v:.6f}" for v in data[wi, ci, 0, :, ti]]])
            signals = [edfio.EdfSignal(data[wi, ci, 0, ch].astype(float), SFREQ,
                       label=name, physical_dimension="uV", physical_range=(-128, 128),
                       prefiltering="SYNTHETIC; HP:0.5Hz LP:45Hz; CAR") for ch, name in enumerate(names)]
            edf = edfio.Edf(signals,
                patient=edfio.Patient(code="SIMULATION", name="SYNTHETIC_NOT_REAL", additional=["NO_HUMAN_SUBJECT"]),
                recording=edfio.Recording(startdate=dt.date(2026, 10, 16), equipment_code="SIM64",
                          additional=["SYNTHETIC_ONLY"]),
                starttime=dt.time(0, 0, 0), data_record_duration=1.0,
                annotations=[edfio.EdfAnnotation(0, 5, "SYNTHETIC_NOT_MEASURED"),
                             edfio.EdfAnnotation(1, 3, "SIMULATED_TASK_ONSET_" + lang)])
            edf.write(root / edf_rel)
            files[f"{lang}_csv"] = csv_rel
            files[f"{lang}_edf"] = edf_rel
            for ri in range(REPEATS):
                records.append({"word_id": w["id"], "hanzi": w["glyph"], "condition": lang,
                                "simulated_repeat": ri+1, "real_human_subject": False,
                                "seed_key": [SEED, wi, ci, ri, 0], "is_synthetic": True})
        words.append({"id": w["id"], "slug": SLUGS[wi], "hanzi": w["glyph"],
                      "pinyin": w["chinese_pinyin"], "kunyomi": w["japanese_kana"], "romaji": ROMAJI[wi],
                      "meaning_zh": w["intended_concept_zh"], "is_synthetic": True,
                      "figures": {"all64": f"figures/{stem}-all64.png", "focus": f"figures/{stem}-focus.png"},
                      "video": f"previews/words/{stem}.mp4", "data": files})
    manifest = {
        "title": "10组汉字与日语训读：64通道合成内言语 EEG 演示",
        "synthetic": True, "persistent_visual_label": LABEL, "real_human_subject_count": 0,
        "seed": SEED, "simulation_type": "sensor-level spatially correlated stochastic mixture",
        "word_specific_empirical_language_effects": False,
        "sampling_frequency_hz": SFREQ, "channel_count": 64, "montage": "MNE BioSemi64 template",
        "coordinate_frame": "head", "unit": "uV", "time_window_s_half_open": [-1, 4],
        "sample_count_per_trial": len(times), "simulated_repeats_per_condition_and_word": REPEATS,
        "simulated_task_duration_s": 3.0, "post_task_display_interval_s": [3, 4],
        "data_shape_word_condition_repeat_channel_time": list(data.shape),
        "reference": "common average computed once over all 64 channels",
        "expected_maximum_reference_rank": 63, "baseline_correction_interval_s": [-1, 0],
        "filter": {"type": "third-order Butterworth forward-backward", "passband_hz": [0.5, 45],
                   "generated_with_guard_seconds_each_side": 2},
        "plotting": {"same_gain_for_every_word_and_condition": True, "recommended_row_spacing_uV": 100,
                     "representative_simulated_repeat": 1,
                     "focus_channels": ["F3", "F4", "FC5", "FC6", "C3", "C4", "CP5", "CP6"]},
        "engineering_amplitude_scale_uV": {"target_median_centered_channel_sd": 6.5, "shared_gain": scale},
        "model_assumptions": [
            "Colored background, alpha/theta/beta mixtures, smooth scalp weights and independent sensor noise.",
            "A shared word-related latent component is an illustrative assumption, not an identified neural semantic code.",
            "Condition-specific symbolic speech envelopes are arbitrary; mora count is not a validated EEG pulse-count rule.",
            "Duration, onset and mixing differences are editable fictional parameters; no general Japanese-greater/slower claim.",
            "Independent simulated repeats are Monte Carlo realizations, not real participants or recorded trials.",
            "No personalized anatomy, MRI, cortical localization, real speech decoding or statistical language-effect claim.",
            "The null example uses identical condition parameters with two independent random draws.",
        ],
        "inputs": {"recorded_eeg_samples_copied": False, "speech_audio_copied": False},
        "words": words,
    }
    write_json(root / "manifest.json", manifest)
    write_json(root / "data/model-parameters.json", {"seed": SEED, "params": params,
        "background_source_sensor_centers": centers, "parameter_status": "ARBITRARY_SIMULATION_PARAMETERS"})
    write_json(root / "data/simulated-trial-index.json", records)
    viewer = {"synthetic": True, "amplitude_unit": "uV", "sfreq_hz": SFREQ,
              "times_s": times.tolist(), "channel_names": names,
              "words": [{**w, "zh": data[wi, 0, 0].round(3).tolist(), "ja": data[wi, 1, 0].round(3).tolist()}
                        for wi, w in enumerate(words)]}
    (root / "viewer-data.json").write_text(json.dumps(viewer, ensure_ascii=False, separators=(",", ":")) + "\n")
    stds = np.std(data.astype(float), axis=-1)
    readout = {
        "synthetic": True, "shape": list(data.shape), "finite": bool(np.isfinite(data).all()),
        "global_min_uV": float(data.min()), "global_max_uV": float(data.max()),
        "median_channel_sd_uV": float(np.median(stds)),
        "channel_sd_5_95_percentiles_uV": np.quantile(stds, [.05, .95]).tolist(),
        "max_abs_common_average_residual_uV": float(np.max(np.abs(data.mean(axis=-2)))),
        "max_abs_baseline_mean_uV": float(np.max(np.abs(data[..., baseline].mean(axis=-1)))),
        "source_arrays_sha256": hashlib.sha256(data.tobytes()).hexdigest(),
    }
    write_json(root / "verification/generation.json", readout)
    assert readout["finite"] and max(abs(data.min()), abs(data.max())) < 128
    print(json.dumps(readout, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
