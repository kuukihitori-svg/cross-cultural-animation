"""Plot one original Curry trial per numeric class, with label limitations."""
from pathlib import Path
import json
import os

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault('MPLCONFIGDIR', str(ROOT / 'review/cache/matplotlib'))
os.environ.setdefault('XDG_CACHE_HOME', str(ROOT / 'review/cache'))
Path(os.environ['MPLCONFIGDIR']).mkdir(parents=True, exist_ok=True)
Path(os.environ['XDG_CACHE_HOME']).mkdir(parents=True, exist_ok=True)
import numpy as np
import matplotlib
matplotlib.use('Agg')
from matplotlib import pyplot as plt, font_manager

cn = ROOT / 'chinese-single-word/extracted'
manifest = json.loads((cn / 'manifest.json').read_text())
font = Path('/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc')
if font.exists():
    font_manager.fontManager.addfont(str(font))
    plt.rcParams['font.family'] = font_manager.FontProperties(fname=str(font)).get_name()
plt.rcParams['axes.unicode_minus'] = False
fig, axes = plt.subplots(5, 2, figsize=(16, 13), sharex=True)
fig.patch.set_facecolor('#f6f7f8')
shown = []
with np.load(cn / manifest['npz_file'], allow_pickle=False) as pack:
    ch = pack['channel_names'].tolist().index('C3')
    for event_type in range(1, 11):
        i = next(i for i, t in enumerate(manifest['trials']) if t['event_type'] == event_type)
        t = manifest['trials'][i]
        ax = axes[(event_type - 1) // 2, (event_type - 1) % 2]
        wave = pack['data_uV'][i, ch]
        times = pack['times_s']
        ax.plot(times, wave, lw=.8, color='#236b9b')
        ax.set_title(f'TTL {event_type:02d} · 程序推导「{t["code_derived_word"]}」 · 试次 {t["curry_trial_1based"]}\n'
                     f'原记录 {t["source_onset_s"]:.3f}–{t["source_onset_s"]+1:.3f} s', loc='left', fontsize=11)
        ax.set_ylabel('原始 C3 电位（µV）', fontsize=9)
        ax.set_xlim(0, 1)
        ax.ticklabel_format(axis='y', style='plain', useOffset=False)
        ax.tick_params(labelsize=9)
        ax.grid(alpha=.18)
        ax.spines[['top', 'right']].set_visible(False)
        if event_type >= 9:
            ax.set_xlabel('原始触发沿之后（s）', fontsize=10)
        shown.append({'event_type': event_type, 'curry_trial_1based': t['curry_trial_1based'],
                      'channel': 'C3', 'source_samples': 1000, 'start_sample': t['sample'],
                      'word_label_basis': t['label_status']})
fig.suptitle('中文独词想象任务：10 类原始 EEG 切片', x=.065, ha='left', y=.97, fontsize=22, fontweight='bold')
fig.text(.065, .928, 'T-MSPD 公开 V4 · S01 · C3 · 1000 Hz · 每段 1 s；包中每类另有 2 个真实试次', fontsize=11, color='#4b5962')
fig.text(.065, .042, '数字 TTL 和时间已由原始 Curry 信号核实；词名按公开刺激图与程序复原，未获原始词序日志。', fontsize=10, color='#8b3c27')
fig.text(.065, .023, '保留全部原始样点和单位；未追加滤波、去基线或归一化。时间是实验提示起点，不是精确心理起点。', fontsize=9, color='#4b5962')
fig.subplots_adjust(top=.885, bottom=.10, left=.065, right=.978, hspace=.58, wspace=.20)
out = ROOT / 'review'
fig.savefig(out / 'chinese-ten-classes.png', dpi=150, facecolor=fig.get_facecolor())
fig.savefig(out / 'chinese-ten-classes.svg', facecolor=fig.get_facecolor())
plt.close(fig)
(out / 'chinese-plot-manifest.json').write_text(json.dumps({'shown': shown, 'matched_japanese_pair': False}, ensure_ascii=False, indent=2)+'\n')
print(str(out / 'chinese-ten-classes.png'))
