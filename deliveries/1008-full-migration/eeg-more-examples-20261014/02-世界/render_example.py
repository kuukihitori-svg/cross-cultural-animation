"""Render task-aligned, unfiltered EEG excerpts; CSV samples are never interpolated.

Usage: python render_comparison.py [--video]
Run in a directory containing comparison-config.json and the two source CSVs.
Requires Python, numpy, pandas, matplotlib; --video also requires ffmpeg.
"""
from pathlib import Path
import argparse
import hashlib
import json
import subprocess

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib import font_manager, ticker
import numpy as np
import pandas as pd


ROOT = Path(__file__).resolve().parent


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--video', action='store_true')
    args = ap.parse_args()
    config = json.loads((ROOT / 'comparison-config.json').read_text())
    font_path = config['font_path']
    if Path(font_path).exists():
        font_manager.fontManager.addfont(font_path)
        plt.rcParams['font.family'] = font_manager.FontProperties(fname=font_path).get_name()
    plt.rcParams.update({'axes.unicode_minus': False, 'font.size': 12,
                         'svg.fonttype': 'none', 'path.simplify': False})
    fig = plt.figure(figsize=(12.8, 7.2), dpi=100, facecolor='#ffffff')
    fig.text(.055, .945, f'中日内言语 EEG｜样例 {config["id"]} · 两句标签均含「{config["shared_word"]}」',
             fontsize=23, weight='bold', color='#192b3a')
    fig.text(.055, .894, '两次真实整句想象记录 · 按任务起点对齐 · 展示前 3 秒',
             fontsize=13, color='#566576')
    lines, cursors, traces, audits = [], [], [], []
    for i, src in enumerate(config['sources']):
        frame = pd.read_csv(ROOT / src['csv'])
        t = frame[src['time_column']].to_numpy(dtype=float) * src.get('time_to_seconds', 1)
        y = frame[src['channel_column']].to_numpy(dtype=float)
        assert len(t) == src['sample_count']
        assert np.isfinite(t).all() and np.isfinite(y).all()
        assert abs(t[0]) < 1e-10
        assert np.allclose(np.diff(t), 1 / src['sampling_frequency_hz'], atol=1e-9)
        assert np.allclose(t, np.arange(len(t)) / src['sampling_frequency_hz'], atol=1e-9)
        assert len(t) / src['sampling_frequency_hz'] == 3
        ax = fig.add_axes([.108, .573 if i == 0 else .226, .852, .216])
        ax.set_facecolor('#f7f9fb')
        ax.plot(t, y, color='#d5dde4', lw=.8, zorder=2)
        line, = ax.plot(t, y, color=src['color'], lw=.9, zorder=3)
        cursor = ax.axvline(0, color='#384c61', lw=1, alpha=.9, visible=False)
        ax.set_xlim(0, 3)
        span = np.ptp(y)
        pad = max(span * .09, 1)
        ax.set_ylim(y.min() - pad, y.max() + pad)
        ax.set_ylabel('电位（μV）', fontsize=12, color='#374e63')
        ax.yaxis.set_major_locator(ticker.MaxNLocator(4))
        ax.ticklabel_format(axis='y', style='plain', useOffset=False)
        ax.set_xticks(np.arange(0, 3.1, .5))
        ax.tick_params(colors='#566576', length=0, labelsize=11, pad=7)
        ax.grid(True, color='#e1e7ec', lw=.6, zorder=1)
        for spine in ax.spines.values():
            spine.set_visible(False)
        label_y = .837 if i == 0 else .49
        fig.text(.055, label_y, src['display_title'], fontsize=15,
                 color=src['color'], weight='bold')
        fig.text(.108, label_y - .034, src['display_metadata'], fontsize=10.6,
                 color='#566576')
        if i == 1:
            ax.set_xlabel('距整句想象任务起点的时间（秒）', fontsize=12, labelpad=8,
                          color='#374e63')
        lines.append(line)
        cursors.append(cursor)
        traces.append((t, y))
        audits.append({'csv': src['csv'], 'csv_sha256': hashlib.sha256(
            (ROOT / src['csv']).read_bytes()).hexdigest(), 'samples': len(t),
            'channel': src['channel_column'], 'first_time_s': float(t[0]),
            'last_time_s': float(t[-1]), 'sampling_frequency_hz': src['sampling_frequency_hz'],
            'minimum_uV': float(y.min()), 'maximum_uV': float(y.max()),
            'finite_values': True, 'uniform_time_grid': True,
            'filtering': False, 'baseline_removal': False, 'normalization': False,
            'waveform_interpolation': False})
    fig.text(.055, .098, f'整句起点 ≠ “{config["shared_word"]}”对应内容的默念时刻。日语文字是数据集的 ASR 转写标签。',
             fontsize=11, color='#4a5c6d')
    fig.text(.055, .058, '不同被试、实验、参考与电极；纵轴各自标尺。原始波形含漂移和伪迹，不能据此判断语言差异。',
             fontsize=10.7, color='#4a5c6d')
    fig.text(.055, .02, '来源：Zhang 等，Chisco（2024），ds005170；Sato 等，NEMAR on007808 v1.0.0。详见附带来源与提取记录。',
             fontsize=9.5, color='#697987')
    hud = fig.text(.96, .896, '', ha='right', fontsize=11, color='#374e63')
    fig.savefig(ROOT / 'comparison.png', dpi=100)
    fig.savefig(ROOT / 'comparison.svg')
    result = {'window_definition': '[0, 3) seconds from whole imagined-speech task onset',
              'word_specific_onset_known': False, 'identical_electrode_locations_verified': False,
              'independent_y_axis_scales': True, 'sources': audits}
    if args.video:
        fps = 30
        hold_start, scan_frames, hold_end = 30, 270, 60
        cmd = ['ffmpeg', '-hide_banner', '-loglevel', 'error', '-y',
               '-f', 'rawvideo', '-pix_fmt', 'rgba', '-s', '1280x720',
               '-r', str(fps), '-i', '-', '-an', '-c:v', 'libx264',
               '-crf', '22', '-preset', 'medium', '-pix_fmt', 'yuv420p',
               '-movflags', '+faststart', str(ROOT / 'comparison.mp4')]
        p = subprocess.Popen(cmd, stdin=subprocess.PIPE)
        try:
            for index in range(hold_start + scan_frames + hold_end):
                progress = min(max((index - hold_start) / (scan_frames - 1), 0), 1)
                end = 3 * progress
                for line, cursor, (t, y) in zip(lines, cursors, traces):
                    count = np.searchsorted(t, end, side='right')
                    line.set_data(t[:count], y[:count])
                    cursor.set_xdata([end, end])
                    cursor.set_visible(True)
                hud.set_text(f't = {end:.3f} 秒  |  1/3 速度展示')
                fig.canvas.draw()
                p.stdin.write(fig.canvas.buffer_rgba())
        finally:
            p.stdin.close()
        assert p.wait() == 0, 'ffmpeg failed'
        result['video'] = {'fps': fps, 'width': 1280, 'height': 720,
                           'duration_s': 12, 'scan_duration_s': 9,
                           'display_playback_rate': '1/3',
                           'source_record_duration_s': 3,
                           'holds_s': [1, 2], 'audio': False,
                           'background': 'Entire unfiltered trace in gray; colored part follows the cursor'}
    (ROOT / 'render-validation.json').write_text(
        json.dumps(result, ensure_ascii=False, indent=2) + '\n')
    plt.close(fig)
    print(json.dumps({'rendered': True, 'video': args.video, 'sources': audits}, ensure_ascii=False))


if __name__ == '__main__':
    main()
