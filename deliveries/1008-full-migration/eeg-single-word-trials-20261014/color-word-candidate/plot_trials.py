#!/usr/bin/env python3
"""Plot actual native-unit EEG, preserving DC and all extraction limitations."""
import json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent
os.environ.setdefault("MPLCONFIGDIR", str(ROOT / "cache/matplotlib"))
os.environ.setdefault("XDG_CACHE_HOME", str(ROOT / "cache"))
(ROOT / "cache/matplotlib").mkdir(parents=True, exist_ok=True)

import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import font_manager


def main():
    manifest = json.loads((ROOT / "manifest.json").read_text())
    fonts = [p for p in font_manager.findSystemFonts() if "NotoSansCJK" in p]
    if fonts:
        font_manager.fontManager.addfont(fonts[0])
        plt.rcParams["font.family"] = font_manager.FontProperties(fname=fonts[0]).get_name()
    plt.rcParams["axes.unicode_minus"] = False
    plot_dir = ROOT / "plots"
    plot_dir.mkdir(exist_ok=True)
    channel = "EEG006"
    assert manifest["channels"][5]["name"] == channel
    assert manifest["channels"][5]["status"] == "good"
    fig, axes = plt.subplots(5, 2, figsize=(16, 13), sharex=True)
    fig.patch.set_facecolor("#f6f7f8")
    words = ["green", "magenta", "orange", "violet", "yellow"]
    colors = ["#0065a8", "#af5189", "#c56d12", "#705db0", "#968315"]
    for row_index, word in enumerate(words):
        items = [item for item in manifest["trials"] if item["actual_word_label"] == word]
        for column_index, item in enumerate(items):
            with np.load(ROOT / item["npz"]["path"]) as data:
                times = np.arange(item["sample_count"]) / manifest["sampling_frequency_hz"]
                wave = data["eeg_volts"][5] * 1e6
            ax = axes[row_index, column_index]
            ax.plot(times, wave, linewidth=.6, color=colors[row_index])
            ax.axvline(item["trigger_offset_from_analysis_start_seconds"], color="#535d66",
                       linestyle="--", linewidth=.8)
            ax.set_title(f"{word} | trial {item['event_row_zero_based'] + 1}\n"
                         f"记录 {item['analysis_start_seconds']:.5f}–{item['analysis_stop_seconds_exclusive']:.5f} s",
                         loc="left", fontsize=11, pad=5)
            ax.set_ylabel("原 EDF 电位（µV）", fontsize=9)
            ax.tick_params(labelsize=8)
            ax.ticklabel_format(axis="y", style="plain", useOffset=False)
            ax.grid(alpha=.18)
            ax.spines[["top", "right"]].set_visible(False)
            ax.set_xlim(0, 6.25)
            ax.set_facecolor("#ffffff")
            if row_index == 4:
                ax.set_xlabel("作者分析窗口内的时间（s）", fontsize=10)
    fig.suptitle("公开颜色词内言语：10 个真实单词试次", x=.065, ha="left", y=.97,
                 fontsize=22, fontweight="bold", color="#152531")
    fig.text(.065, .928, "ds007591 · covert · EEG006（标记 good）· 256 Hz · 6.25 s 作者分析窗口",
             fontsize=11, color="#4b5962")
    fig.text(.065, .042, "英文词标签按原数据保留；实际日语词形未核实，本图不构成中日文字对比。",
             fontsize=11, color="#8b3c27")
    fig.text(.065, .023, "每窗含 5 次计划重复；虚线为记录触发沿。保留原始直流偏置和前置放大增益；未滤波、归一化或推断心理起点。",
             fontsize=9, color="#4b5962")
    fig.subplots_adjust(top=.885, bottom=.10, left=.065, right=.978, hspace=.58, wspace=.20)
    fig.savefig(plot_dir / "ten_real_word_trials.png", dpi=150, facecolor=fig.get_facecolor())
    plt.close(fig)
    print(plot_dir / "ten_real_word_trials.png")


if __name__ == "__main__":
    main()
