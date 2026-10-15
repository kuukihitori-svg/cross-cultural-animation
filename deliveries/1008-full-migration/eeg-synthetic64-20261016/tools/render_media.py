#!/usr/bin/env python3
"""Render explicitly synthetic 64-channel EEG figures and videos.

Input files are read only. Outputs are derived PNG/MP4 media under --root.
No acquired EEG template, repository download script, or network is used.
"""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
import shutil
import subprocess
import tempfile

import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import font_manager
from PIL import Image, ImageDraw, ImageFont

WIDTH, HEIGHT, FPS = 1920, 1080, 30
SECONDS_PER_WORD = 6
DISCLAIMER = "合成模拟 SYNTHETIC / 非实测；差异为模型设定"
TEAL, AMBER = "#087F84", "#BD7416"
INK, MUTED, GRID = "#172D40", "#526578", "#DFE7EC"
FOCUS = ["F3", "F4", "FC5", "FC6", "C3", "C4", "CP5", "CP6"]
FONT_CANDIDATES = [
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/opentype/noto/NotoSansCJKsc-Regular.otf",
]


def output_path(root: Path, relative: str) -> Path:
    p = (root / relative).resolve()
    if root != p and root not in p.parents:
        raise ValueError(f"Output leaves package root: {relative!r}")
    p.parent.mkdir(parents=True, exist_ok=True)
    return p


def find_font() -> str:
    for p in FONT_CANDIDATES:
        if Path(p).is_file():
            return p
    matches = list(Path("/usr/share/fonts").rglob("NotoSansCJK*"))
    if matches:
        return str(matches[0])
    raise RuntimeError("Noto Sans CJK is required for Chinese and Japanese labels.")


def configure_font(path: str):
    font_manager.fontManager.addfont(path)
    plt.rcParams.update({
        "font.family": font_manager.FontProperties(fname=path).get_name(),
        "axes.unicode_minus": False,
        "path.simplify": False,
        "savefig.facecolor": "white",
    })


def read_inputs(root: Path):
    path = root / "data/synthetic_10words_64ch.npz"
    with np.load(path, allow_pickle=False) as z:
        x = np.asarray(z["data_uV"], dtype=np.float64)
        t = np.asarray(z["times_s"], dtype=np.float64)
        channels = [str(c) for c in z["channel_names"]]
        conditions = [str(c) for c in z["condition_names"]]
        coords = np.asarray(z["coords_m"], dtype=np.float64)
    if x.shape != (10, 2, 8, 64, 1280):
        raise ValueError(f"Unexpected synthetic data shape: {x.shape}")
    if t.shape != (1280,) or not np.allclose(
        t, -1 + np.arange(1280) / 256, rtol=0, atol=1e-10
    ):
        raise ValueError("Expected exact time grid [-1,4) at 256 Hz.")
    if len(channels) != 64 or len(set(channels)) != 64:
        raise ValueError("Expected 64 unique channel names.")
    if conditions != ["zh", "ja"]:
        raise ValueError(f"Unexpected language order: {conditions}")
    if coords.shape != (64, 3) or not np.isfinite(coords).all():
        raise ValueError("Invalid head-frame coordinates.")
    if not np.isfinite(x).all():
        raise ValueError("Non-finite synthetic EEG.")
    manifest = json.loads((root / "manifest.json").read_text(encoding="utf-8"))
    words = manifest["words"]
    if len(words) != 10:
        raise ValueError("Expected ten manifest words.")
    required = {"id", "slug", "hanzi", "pinyin", "kunyomi", "romaji", "meaning_zh", "figures", "video"}
    for word in words:
        if not required.issubset(word):
            raise ValueError(f"Incomplete word metadata: {word}")
    indices = [channels.index(name) for name in FOCUS]
    # One scale for every word, condition and selected channel. No per-panel,
    # per-channel or per-language amplitude normalization is performed.
    selected_max = float(np.max(np.abs(x[:, :, 0])))
    spacing = max(20.0, math.ceil(2.4 * selected_max / 10) * 10.0)
    return x, t, channels, words, indices, spacing


def draw_traces(ax, t, values, names, spacing, color, label_size, line_width):
    n = len(names)
    offsets = np.arange(n - 1, -1, -1, dtype=float) * spacing
    for y, offset in zip(values, offsets):
        ax.plot(t, y + offset, color=color, linewidth=line_width, antialiased=True)
    for offset in offsets:
        ax.axhline(offset, color=GRID, linewidth=.35, zorder=0)
    ax.axvline(0, color="#7B8B99", linewidth=.8, linestyle="--", zorder=1)
    ax.set_xlim(-1, 4)
    ax.set_ylim(-spacing / 2, (n - .5) * spacing)
    ax.set_yticks(offsets)
    ax.set_yticklabels(names, fontsize=label_size, color=INK)
    ax.set_xticks([-1, 0, 1, 2, 3, 4])
    ax.tick_params(axis="x", labelsize=11, colors=MUTED, length=0, pad=5)
    ax.tick_params(axis="y", length=0, pad=6)
    ax.grid(axis="x", color=GRID, linewidth=.5)
    ax.set_xlabel("相对模拟提示起点 / s", fontsize=12, color=MUTED, labelpad=5)
    for spine in ax.spines.values():
        spine.set_color("#CBD5DF")


def figure_for_word(word, pair, t, channels, spacing, selected=None, tall=False):
    names = channels if selected is None else [channels[i] for i in selected]
    data = pair if selected is None else pair[:, selected, :]
    size = (20, 22) if tall else (19.2, 10.8)
    fig = plt.figure(figsize=size, dpi=100, facecolor="white")
    fig.text(.5, .965 if tall else .955,
             f"{word['id']} / 10  {word['hanzi']}  ·  {word['meaning_zh']}",
             ha="center", va="center", fontsize=27, color=INK, weight="bold")
    fig.text(.5, .925 if tall else .905, DISCLAIMER,
             ha="center", va="center", fontsize=18, color="#A52328", weight="bold",
             bbox={"facecolor": "#FFF0EC", "edgecolor": "#F0C1B8", "pad": 7})
    fig.text(.5, .893 if tall else .855,
             f"{len(names)} 通道  ·  256 Hz  ·  第1/8次模拟重复  ·  电位单位 µV  ·  提示 t=0",
             ha="center", fontsize=13, color=MUTED)
    fig.text(.072, .864 if tall else .812,
             f"中文内言语（模拟）   {word['hanzi']}  / {word['pinyin']}",
             fontsize=16, color=TEAL, weight="bold")
    fig.text(.565, .864 if tall else .812,
             f"日本語の内言語（模擬）   {word['hanzi']} / {word['kunyomi']} / {word['romaji']}",
             fontsize=16, color=AMBER, weight="bold")
    bottom, height = (.08, .765) if tall else (.14, .64)
    axes = []
    for i, (left, color) in enumerate(((.072, TEAL), (.565, AMBER))):
        ax = fig.add_axes([left, bottom, .405, height])
        draw_traces(ax, t, data[i], names, spacing, color,
                    11 if tall else (7.6 if len(names) == 64 else 13),
                    .62 if len(names) == 64 else .8)
        axes.append(ax)
    fig.text(.072, .043 if tall else .065,
             f"所有词和两种语言共用比例：相邻通道基线间隔 {spacing:g} µV；无逐通道归一化。",
             fontsize=11.5, color=MUTED)
    fig.text(.072, .021 if tall else .027,
             "通道名是模拟传感器标签；这些信号不证明任何真实语言、文字系统或脑区差异。",
             fontsize=11.5, color=MUTED)
    fig.canvas.draw()
    boxes = [(a.get_window_extent().x0, HEIGHT - a.get_window_extent().y1,
              a.get_window_extent().x1, HEIGHT - a.get_window_extent().y0)
             for a in axes] if not tall else []
    return fig, boxes


def save_figure(fig, path):
    fig.savefig(path, dpi=100)
    plt.close(fig)
    with Image.open(path) as im:
        im.verify()


def build_overview(root, words, font_path):
    thumb_w, thumb_h, header_h = 960, 540, 140
    out = Image.new("RGB", (2 * thumb_w, 5 * thumb_h + header_h), "white")
    draw = ImageDraw.Draw(out)
    font_title = ImageFont.truetype(font_path, 34)
    font_warning = ImageFont.truetype(font_path, 26)
    draw.text((45, 20), "10词 × 中日两条件 · 相同64通道模拟EEG总览", font=font_title, fill=INK)
    draw.text((45, 78), DISCLAIMER, font=font_warning, fill="#A52328")
    for i, word in enumerate(words):
        path = output_path(root, word["figures"]["focus"])
        with Image.open(path) as im:
            thumb = im.convert("RGB").resize((thumb_w, thumb_h), Image.Resampling.LANCZOS)
        out.paste(thumb, ((i % 2) * thumb_w, header_h + (i // 2) * thumb_h))
    path = output_path(root, "figures/10words-overview.png")
    out.save(path)
    return path


def checked_run(command):
    result = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    if result.returncode:
        raise RuntimeError(f"Media command failed: {result.stderr[-6000:]}")
    return result


def encode_word(path, base, axes_boxes, font_path):
    command = [
        "ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
        "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{WIDTH}x{HEIGHT}",
        "-r", str(FPS), "-i", "pipe:0", "-an",
        "-c:v", "libx264", "-preset", "fast", "-crf", "20", "-threads", "2",
        "-pix_fmt", "yuv420p", "-g", "90", "-movflags", "+faststart", str(path)
    ]
    clock_font = ImageFont.truetype(font_path, 20)
    with tempfile.TemporaryFile() as err:
        process = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=err)
        try:
            for index in range(FPS * SECONDS_PER_WORD):
                # 0.5-second first hold, five-second 1x cursor, 0.5-second final hold.
                signal_s = float(np.clip(index / FPS - .5, 0, 5) - 1)
                frame = base.copy()
                draw = ImageDraw.Draw(frame)
                for left, top, right, bottom in axes_boxes:
                    x = left + (signal_s + 1) / 5 * (right - left)
                    draw.line([(round(x), round(top)), (round(x), round(bottom))],
                              fill="#263C4E", width=2)
                draw.rectangle((1438, 995, 1900, 1032), fill="white")
                draw.text((1450, 998), f"t = {signal_s:+.3f} s  |  1× 游标显示",
                          font=clock_font, fill=INK)
                process.stdin.write(frame.tobytes())
            process.stdin.close()
            if process.wait():
                err.seek(0)
                raise RuntimeError(err.read().decode("utf-8", errors="replace"))
        except BaseException:
            if process.stdin and not process.stdin.closed:
                process.stdin.close()
            if process.poll() is None:
                process.kill()
            process.wait()
            raise


def probe_video(path, seconds, width, height):
    probe = checked_run([
        "ffprobe", "-v", "error", "-count_frames", "-show_streams", "-show_format",
        "-of", "json", str(path)
    ])
    info = json.loads(probe.stdout)
    streams = info["streams"]
    videos = [s for s in streams if s["codec_type"] == "video"]
    if len(videos) != 1 or any(s["codec_type"] == "audio" for s in streams):
        raise ValueError(f"Expected one video and no audio: {path}")
    s = videos[0]
    if (int(s["width"]), int(s["height"])) != (width, height):
        raise ValueError(f"Wrong dimensions: {path}")
    if s["codec_name"] != "h264" or s["pix_fmt"] != "yuv420p" or s["avg_frame_rate"] != "30/1":
        raise ValueError(f"Wrong video format: {path}")
    if int(s["nb_read_frames"]) != seconds * FPS:
        raise ValueError(f"Wrong frame count: {path}")
    if abs(float(info["format"]["duration"]) - seconds) > .02:
        raise ValueError(f"Wrong duration: {path}")
    # Full audio/video decoder check; this does not claim manual frame review.
    checked_run(["ffmpeg", "-v", "error", "-i", str(path), "-f", "null", "-"])
    data = path.read_bytes()
    if not (0 <= data.find(b"moov") < data.find(b"mdat")):
        raise ValueError(f"MP4 faststart missing: {path}")
    return {"path": str(path), "bytes": path.stat().st_size, "frames": seconds * FPS,
            "duration_s": seconds, "width": width, "height": height,
            "codec": "h264", "pixel_format": "yuv420p", "fps": FPS,
            "full_decode_passed": True, "faststart": True}


def render(root: Path, figures_only=False):
    root = root.resolve()
    for binary in ("ffmpeg", "ffprobe"):
        if not shutil.which(binary):
            raise RuntimeError(f"{binary} is required.")
    font_path = find_font()
    configure_font(font_path)
    x, t, channels, words, focus_indices, spacing = read_inputs(root)
    generated, clips, video_checks = [], [], []
    for i, word in enumerate(words):
        pair = x[i, :, 0]
        full = output_path(root, word["figures"]["all64"])
        fig, _ = figure_for_word(word, pair, t, channels, spacing, tall=True)
        save_figure(fig, full)
        generated.append(str(full))
        focus = output_path(root, word["figures"]["focus"])
        fig, _ = figure_for_word(word, pair, t, channels, spacing, selected=focus_indices)
        save_figure(fig, focus)
        generated.append(str(focus))
        if not figures_only:
            fig, boxes = figure_for_word(word, pair, t, channels, spacing)
            base = Image.fromarray(np.asarray(fig.canvas.buffer_rgba())[:, :, :3].copy(), "RGB")
            plt.close(fig)
            clip = output_path(root, word["video"])
            encode_word(clip, base, boxes, font_path)
            clips.append(clip)
            video_checks.append(probe_video(clip, 6, WIDTH, HEIGHT))
        print(json.dumps({"word": word["hanzi"], "complete": True,
                          "common_channel_spacing_uV": spacing}), flush=True)
    overview = build_overview(root, words, font_path)
    generated.append(str(overview))
    if not figures_only:
        hd = output_path(root, "previews/synthetic-10words-64ch-1080p.mp4")
        light = output_path(root, "previews/synthetic-10words-64ch-720p.mp4")
        with tempfile.TemporaryDirectory(prefix="synthetic-eeg-concat-") as temporary:
            listing = Path(temporary) / "clips.txt"
            listing.write_text("".join("file '" + str(p).replace("'", "'\\''") + "'\n" for p in clips))
            checked_run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-f", "concat",
                         "-safe", "0", "-i", str(listing), "-c", "copy",
                         "-movflags", "+faststart", str(hd)])
        checked_run([
            "ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", str(hd),
            "-vf", "scale=1280:720", "-an", "-c:v", "libx264", "-preset", "fast",
            "-b:v", "750k", "-maxrate", "900k", "-bufsize", "1800k", "-threads", "2",
            "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(light)
        ])
        if light.stat().st_size >= 8_000_000:
            raise ValueError("720p viewing version exceeds the 8 MB target.")
        poster = output_path(root, "figures/video-preview.png")
        checked_run(["ffmpeg", "-v", "error", "-y", "-ss", "3", "-i", str(hd),
                     "-frames:v", "1", str(poster)])
        generated.append(str(poster))
        video_checks.extend([probe_video(hd, 60, WIDTH, HEIGHT),
                             probe_video(light, 60, 1280, 720)])
    result = {
        "synthetic": True, "disclaimer": DISCLAIMER, "selected_repeat_one_based": 1,
        "common_channel_spacing_uV": spacing, "independent_amplitude_scaling": False,
        "focus_channels": FOCUS, "figures": generated, "videos": video_checks,
        "source_inputs_modified": False,
    }
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True, help="Simulation package root")
    parser.add_argument("--figures-only", action="store_true")
    args = parser.parse_args()
    render(args.root, figures_only=args.figures_only)


if __name__ == "__main__":
    main()

