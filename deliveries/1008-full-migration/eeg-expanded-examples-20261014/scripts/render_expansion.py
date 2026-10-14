#!/usr/bin/env python3
"""Render verified, native-sample Chinese/Japanese EEG excerpts.

Requires both extraction manifests and actual CSV files. Does not synthesize,
filter, baseline-correct, normalize, average, resample, or choose electrodes
using the observed waveform. Matplotlib receives every CSV sample in order.
The video shows the entire trace, with a slowed cursor over the 3 s window.
"""
from __future__ import annotations

import argparse
from concurrent.futures import ProcessPoolExecutor
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import subprocess
import textwrap

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.font_manager import FontProperties
from matplotlib.ticker import MaxNLocator, ScalarFormatter
import numpy as np


WIDTH, HEIGHT, DPI, FPS, DURATION = 1280, 720, 100, 30, 12
FONT = "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"
BOLD_FONT = "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc"
BG, INK, MUTED = "#f7f9fc", "#14243a", "#536275"
CN_COLOR, JP_COLOR = "#177fba", "#ca6942"
AX_RECT = [(0.090, 0.520, 0.880, 0.210), (0.090, 0.180, 0.880, 0.210)]
plt.rcParams.update({"font.family": "sans-serif", "axes.unicode_minus": False,
                     "svg.fonttype": "path", "path.simplify": False,
                     "agg.path.chunksize": 0})


def utc_now():
    return datetime.now(timezone.utc).isoformat()


def file_info(path: Path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return {"bytes": path.stat().st_size, "sha256": digest.hexdigest()}


def read_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path: Path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(path.suffix + ".tmp")
    temp.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temp.replace(path)


def load_case(root: Path, candidate: dict):
    name = f"{candidate['id']}-{candidate['shared_word']}"
    cn_dir, jp_dir = root / "chinese" / name, root / "japanese" / name
    cn_meta = read_json(cn_dir / "chinese-extraction.json")
    jp_meta = read_json(jp_dir / "japanese-extraction.json")
    cn_path, jp_path = cn_dir / "chinese-raw.csv", jp_dir / "japanese-raw.csv"
    cn, jp = np.genfromtxt(cn_path, delimiter=",", names=True), np.genfromtxt(jp_path, delimiter=",", names=True)
    # Fail closed when files are missing, unfinished, mismatched, or altered.
    if cn_meta["original_chinese_text"] != candidate["chinese_text"]:
        raise ValueError(f"{name}: Chinese original label changed")
    if jp_meta["event_original_row"]["value"] != candidate["japanese_ASR_label"]:
        raise ValueError(f"{name}: Japanese original ASR label changed")
    if cn_meta["csv_sha256"] != file_info(cn_path)["sha256"]:
        raise ValueError(f"{name}: Chinese CSV hash does not match extraction")
    if jp_meta["files"]["japanese-raw.csv"]["sha256"] != file_info(jp_path)["sha256"]:
        raise ValueError(f"{name}: Japanese CSV hash does not match extraction")
    if not cn_meta["no_added_filter_baseline_normalization_average_reference_resampling"]:
        raise ValueError(f"{name}: unexpected Chinese preprocessing")
    if not jp_meta["no_added_filter_baseline_normalization_rereference_resampling_or_average"]:
        raise ValueError(f"{name}: unexpected Japanese preprocessing")
    signals = []
    for values, column, hz, count in [(cn, "Cz_uV", 1000, 3000), (jp, "EEG001_uV", 1200, 3600)]:
        t, y = np.asarray(values["time_s"]), np.asarray(values[column])
        expected = np.arange(count, dtype=float) / hz
        if t.shape != (count,) or y.shape != (count,) or not np.isfinite(y).all():
            raise ValueError(f"{name}: invalid {column} native sample count or values")
        if not np.allclose(t, expected, rtol=0, atol=5.1e-10):
            raise ValueError(f"{name}: invalid {column} native time base")
        signals.append((t, y))
    if cn_meta["sampling_hz"] != 1000 or cn_meta["samples"] != 3000:
        raise ValueError(f"{name}: Chinese sampling metadata mismatch")
    if jp_meta["native_sampling_hz"] != 1200 or jp_meta["native_points"] != 3600:
        raise ValueError(f"{name}: Japanese sampling metadata mismatch")
    return name, cn_meta, jp_meta, signals, [cn_path, jp_path]


def label(fig, x, y, s, size=14, color=INK, bold=False, **kwargs):
    return fig.text(x, y, s, fontsize=size, color=color,
                    fontproperties=FontProperties(fname=BOLD_FONT if bold else FONT), **kwargs)


def wrap_cjk(s: str, width=54):
    """Keep the complete source label; never append invented punctuation."""
    return "\n".join(textwrap.wrap(s, width=width, break_long_words=True,
                                  break_on_hyphens=False, replace_whitespace=False))


def plot_axis(fig, rectangle, signal, color):
    ax = fig.add_axes(rectangle, facecolor="white")
    t, y = signal
    ax.plot(t, y, color=color, linewidth=0.75, antialiased=True)
    low, high = float(y.min()), float(y.max())
    pad = max((high - low) * .08, .5)
    ax.set_ylim(low - pad, high + pad)
    ax.set_xlim(0, 3)
    ax.set_xticks(np.arange(0, 3.01, .5))
    ax.yaxis.set_major_locator(MaxNLocator(4))
    formatter = ScalarFormatter(useOffset=False)
    formatter.set_scientific(False)
    ax.yaxis.set_major_formatter(formatter)
    ax.set_ylabel("µV", fontsize=12, color=MUTED)
    ax.tick_params(axis="both", labelsize=11, colors=MUTED, length=3)
    for spine in ax.spines.values():
        spine.set_color("#d6dfeb")
    ax.grid(True, color="#e7edf5", linewidth=.65)
    return ax, {"source_min_uV": low, "source_max_uV": high,
                "axis_limits_uV": [low-pad, high+pad], "plotted_samples": len(y)}


def figure_for_case(candidate, cn_meta, jp_meta, signals):
    fig = plt.figure(figsize=(WIDTH / DPI, HEIGHT / DPI), dpi=DPI, facecolor=BG)
    label(fig, .035, .943, "中日同形汉字词 · EEG 原始样例", 21, bold=True)
    label(fig, .97, .945, f"新增 {candidate['id']} / 10", 13, MUTED, ha="right")
    label(fig, .035, .864, candidate["shared_word"], 30, bold=True)
    label(fig, .155, .880, "日语辞典读音  " + candidate["japanese_dictionary_reading"], 15, bold=True)
    label(fig, .155, .848, "读音仅作文字注释；未核验本试次发音", 12, MUTED)
    playback = label(fig, .97, .867, "原始任务窗口 0–3 s", 13, MUTED, ha="right")

    cn_run = re.search(r"run-([0-9]+)", cn_meta["edf_path"])
    cn_run_text = f" · run-{cn_run.group(1)}" if cn_run else ""
    label(fig, .045, .790, "中文原句  " + candidate["chinese_text"], 17, CN_COLOR, bold=True)
    label(fig, .045, .753, f"Chisco · sub-01{cn_run_text} · 想象言语 · Cz · 1000 Hz / 3000 点", 12, MUTED)

    # The longest ASR label occupies two lines above the Japanese axis.
    jp_title = wrap_cjk("日语原句（作者 ASR）  " + candidate["japanese_ASR_label"], 54)
    jp_multiline = "\n" in jp_title
    label(fig, .045, .470, jp_title, 15.0, JP_COLOR, bold=True, va="top", linespacing=1.2)
    record = jp_meta["recording"].replace("ses-", "").replace("_", " · ")
    label(fig, .045, .375 if jp_multiline else .405,
          f"Sato / NEMAR · sub-01 · {record} · covert 内言语 · EEG001 · 1200 Hz / 3600 点", 11.3, MUTED)

    axes, stats = [], []
    rectangles = [AX_RECT[0], (0.090, 0.180, 0.880, 0.180) if jp_multiline else AX_RECT[1]]
    for rect, signal, color in zip(rectangles, signals, (CN_COLOR, JP_COLOR)):
        ax, stat = plot_axis(fig, rect, signal, color)
        axes.append(ax)
        stats.append(stat)
    label(fig, .97, .130, "相对各自任务起点的时间 / s（非目标词出现时刻）", 11.8, MUTED, ha="right")
    label(fig, .035, .084, "不同整句、任务、非配对被试、设备及电极；各自纵轴保持真实数值。", 12.7, INK)
    label(fig, .035, .053, "未加滤波、去基线、归一化、平均或重采样；保留原始直流偏移与可能伪迹。", 12.1, MUTED)
    label(fig, .035, .023, "ASR 标签可能有误；这些样例不能支持语言差异或表音／表意文字系统效应。", 12.1, MUTED)
    # Use the provided font also for the small axis-label text.
    for ax in axes:
        ax.yaxis.label.set_fontproperties(FontProperties(fname=FONT))
        for tick in ax.get_xticklabels() + ax.get_yticklabels():
            tick.set_fontproperties(FontProperties(fname=FONT, size=11))
    return fig, axes, playback, stats


def ffprobe(path: Path):
    run = subprocess.run(["ffprobe", "-v", "error", "-show_streams", "-show_format",
                          "-of", "json", str(path)], check=True, capture_output=True, text=True)
    result = json.loads(run.stdout)
    video = [s for s in result["streams"] if s["codec_type"] == "video"]
    return {"format": result["format"], "video_stream": video[0],
            "audio_streams": len([s for s in result["streams"] if s["codec_type"] == "audio"])}


def validate_video(path: Path, seconds: int):
    probe = ffprobe(path)
    v = probe["video_stream"]
    expected_frames = seconds * FPS
    if (v["codec_name"] != "h264" or v["width"] != WIDTH or v["height"] != HEIGHT
            or v["pix_fmt"] != "yuv420p" or probe["audio_streams"] != 0
            or int(v["nb_frames"]) != expected_frames
            or abs(float(probe["format"]["duration"]) - seconds) > .002):
        raise ValueError(f"Unexpected video format, duration, or frames: {path}")
    decoded = subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-threads", "2",
                              "-i", str(path), "-f", "null", "-"], capture_output=True, text=True)
    if decoded.returncode or decoded.stderr.strip():
        raise ValueError(f"Full decode failed: {path}: {decoded.stderr}")
    # Confirm faststart from the actual top-level MP4 atom positions.
    atoms = {}
    with path.open("rb") as stream:
        while stream.tell() < path.stat().st_size:
            offset = stream.tell()
            head = stream.read(8)
            if len(head) != 8:
                raise ValueError(f"Truncated MP4 atom in {path}")
            size, kind = int.from_bytes(head[:4], "big"), head[4:].decode("ascii", errors="replace")
            if size == 1:
                size = int.from_bytes(stream.read(8), "big")
            elif size == 0:
                size = path.stat().st_size - offset
            if size < 8 or offset + size > path.stat().st_size:
                raise ValueError(f"Invalid MP4 atom size in {path}")
            atoms.setdefault(kind, offset)
            stream.seek(offset + size)
    faststart = "moov" in atoms and "mdat" in atoms and atoms["moov"] < atoms["mdat"]
    if not faststart:
        raise ValueError(f"MP4 moov atom is not before mdat: {path}")
    return {"ffprobe": probe, "expected_frames": expected_frames,
            "full_decode_exit_code": decoded.returncode, "full_decode_stderr": decoded.stderr,
            "top_level_atom_first_offsets": atoms, "faststart_moov_before_mdat": faststart,
            "checked_utc": utc_now(), **file_info(path)}


def render_video(fig, axes, playback, path: Path):
    """One second start hold, nine second cursor scan, two second end hold."""
    cursors = [ax.axvline(0, color=INK, linewidth=1.25, alpha=.85, animated=True) for ax in axes]
    playback.set_animated(True)
    fig.canvas.draw()
    background = fig.canvas.copy_from_bbox(fig.bbox)
    command = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-f", "rawvideo",
               "-pixel_format", "rgb24", "-video_size", f"{WIDTH}x{HEIGHT}",
               "-framerate", str(FPS), "-i", "pipe:0", "-an", "-c:v", "libx264",
               "-preset", "fast", "-crf", "22", "-pix_fmt", "yuv420p",
               "-threads", "2", "-movflags", "+faststart", str(path)]
    log_path = path.with_suffix(".ffmpeg.log")
    with log_path.open("wb") as log:
        process = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=log)
        try:
            for frame in range(FPS * DURATION):
                video_s = frame / FPS
                signal_s = min(3.0, max(0.0, (video_s - 1.0) / 3.0))
                fig.canvas.restore_region(background)
                for ax, cursor in zip(axes, cursors):
                    cursor.set_xdata([signal_s, signal_s])
                    ax.draw_artist(cursor)
                playback.set_text(f"游标 {signal_s:.3f} s  ·  1/3 速播放")
                fig.draw_artist(playback)
                rgb = np.asarray(fig.canvas.buffer_rgba())[:, :, :3].copy()
                process.stdin.write(rgb.tobytes())
            process.stdin.close()
            if process.wait() != 0:
                raise RuntimeError(f"ffmpeg encoding failed; see {log_path}")
        except BaseException:
            process.kill()
            process.wait()
            raise
    for cursor in cursors:
        cursor.remove()
    playback.set_animated(False)


def render_case(task):
    root_string, candidate, static_only = task
    root = Path(root_string)
    name, cn_meta, jp_meta, signals, input_paths = load_case(root, candidate)
    out = root / "comparisons" / name
    out.mkdir(parents=True, exist_ok=True)
    fig, axes, playback, stats = figure_for_case(candidate, cn_meta, jp_meta, signals)
    png, svg, video = out / "comparison.png", out / "comparison.svg", out / "comparison-12s-720p.mp4"
    fig.savefig(png, dpi=DPI, facecolor=BG)
    fig.savefig(svg, facecolor=BG)
    validation = None
    if not static_only:
        render_video(fig, axes, playback, video)
        validation = validate_video(video, DURATION)
    plt.close(fig)
    manifest = {"id": candidate["id"], "shared_word": candidate["shared_word"],
                "rendered_utc": utc_now(), "canvas_pixels": [WIDTH, HEIGHT],
                "render_script_sha256": file_info(Path(__file__))["sha256"],
                "candidate_label_fields": {k: candidate[k] for k in
                                           ["id", "shared_word", "chinese_text", "japanese_ASR_label", "japanese_dictionary_reading"]},
                "input_files": {str(p.relative_to(root)): file_info(p) for p in input_paths},
                "native_window_half_open_s": [0, 3],
                "fixed_chinese_display_channel": "Cz", "fixed_japanese_display_channel": "EEG001",
                "chinese_signal": stats[0], "japanese_signal": stats[1],
                "all_samples_plotted_in_original_order": True,
                "added_signal_transformations": [], "y_axes_are_independent_and_numeric": True,
                "target_word_onset_claimed": False, "language_effect_claimed": False,
                "video_timing": {"duration_s": DURATION, "fps": FPS,
                                 "initial_hold_s": 1, "cursor_sweep_s": 9, "final_hold_s": 2,
                                 "signal_seconds_per_video_second_during_sweep": 1/3},
                "files": {p.name: file_info(p) for p in (png, svg)},
                "video_validation": validation}
    if video.exists() and validation:
        manifest["files"][video.name] = file_info(video)
    write_json(out / "render-manifest.json", manifest)
    return manifest


def concat_videos(root: Path, names: list[str], output_name: str):
    out = root / "comparisons"
    listing = out / (Path(output_name).stem + ".concat.txt")
    # Relative paths avoid shell interpretation and make reruns portable.
    listing.write_text("".join(f"file '{name}/comparison-12s-720p.mp4'\n" for name in names), encoding="utf-8")
    video = out / output_name
    subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-f", "concat",
                    "-safe", "0", "-i", str(listing), "-map", "0:v:0", "-c", "copy",
                    "-an", "-threads", "2", "-movflags", "+faststart", str(video)], check=True)
    return {"path": str(video.relative_to(root)), **validate_video(video, DURATION * len(names))}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--ids", nargs="*", help="Optionally render specific candidate IDs")
    parser.add_argument("--jobs", type=int, default=2)
    parser.add_argument("--static-only", action="store_true")
    parser.add_argument("--skip-existing", action="store_true", help="Reuse only complete, hash-matching render manifests")
    args = parser.parse_args()
    if args.jobs < 1 or args.jobs > 3:
        parser.error("--jobs must be between 1 and 3 (ffmpeg uses two threads per job)")
    root = args.root.resolve()
    candidates = read_json(root / "candidates.json")["candidates"]
    selected = [c for c in candidates if not args.ids or c["id"] in args.ids]
    if not selected:
        parser.error("No requested candidate IDs exist")
    # Verify all selected inputs before starting any expensive rendering.
    for candidate in selected:
        load_case(root, candidate)
    manifests, work = [], []
    for candidate in selected:
        manifest_path = root / "comparisons" / f"{candidate['id']}-{candidate['shared_word']}" / "render-manifest.json"
        if args.skip_existing and manifest_path.exists():
            previous = read_json(manifest_path)
            out = manifest_path.parent
            inputs_ok = all(file_info(root / path) == info for path, info in previous["input_files"].items())
            files_ok = all((out / path).exists() and file_info(out / path) == info for path, info in previous["files"].items())
            script_ok = previous.get("render_script_sha256") == file_info(Path(__file__))["sha256"]
            labels_ok = previous.get("candidate_label_fields") == {k: candidate[k] for k in
                             ["id", "shared_word", "chinese_text", "japanese_ASR_label", "japanese_dictionary_reading"]}
            if inputs_ok and files_ok and script_ok and labels_ok and (args.static_only or previous.get("video_validation")):
                manifests.append(previous)
                continue
        work.append((str(root), candidate, args.static_only))
    with ProcessPoolExecutor(max_workers=args.jobs) as pool:
        for manifest in pool.map(render_case, work):
            manifests.append(manifest)
            print(json.dumps({"rendered": manifest["id"], "word": manifest["shared_word"]}, ensure_ascii=False), flush=True)
    manifests.sort(key=lambda m: m["id"])
    validation = {"completed_utc": utc_now(), "case_count": len(manifests),
                  "static_only": args.static_only, "cases": manifests, "compilations": []}
    if len(selected) == 10 and not args.static_only:
        names = [f"{c['id']}-{c['shared_word']}" for c in selected]
        for group, filename in [(names, "ten-examples-compilation-120s-720p.mp4"),
                                (names[:5], "examples-01-05-compilation-60s-720p.mp4"),
                                (names[5:], "examples-06-10-compilation-60s-720p.mp4")]:
            validation["compilations"].append(concat_videos(root, group, filename))
            print(json.dumps({"validated_compilation": filename}, ensure_ascii=False), flush=True)
    write_json(root / "render-validation.json", validation)


if __name__ == "__main__":
    main()
