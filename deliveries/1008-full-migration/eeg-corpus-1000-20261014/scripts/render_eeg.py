#!/usr/bin/env python3
"""Plot every native sample of each successfully acquired EEG pair."""
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path
import argparse
import hashlib
import json
import textwrap
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.font_manager import FontProperties
from matplotlib.ticker import ScalarFormatter, MaxNLocator
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
FONT = '/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc'
COLORS = ('#147ba3', '#c06536')
plt.rcParams.update({'path.simplify':False, 'svg.fonttype':'path',
                     'axes.unicode_minus':False, 'agg.path.chunksize':0})

def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def put(fig,x,y,s,size=12,color='#24364b',**kwargs):
    return fig.text(x,y,s,fontproperties=FontProperties(fname=FONT,size=size),
                    color=color,**kwargs)

def wrap(s,width=68):
    return '\n'.join(textwrap.wrap(s,width=width,break_on_hyphens=False,
                                  replace_whitespace=False))

def render(case):
    ident=case['case_id']
    paths=[ROOT/'eeg'/lang/ident/f'{lang}-raw.csv' for lang in ('chinese','japanese')]
    if not all(p.exists() for p in paths):
        return {'case_id':ident,'word':case['word'],'state':'not_extracted'}
    vals=[np.genfromtxt(p,delimiter=',',names=True) for p in paths]
    specs=[('Cz_uV',1000,3000),('EEG001_uV',1200,3600)]
    stats=[]
    for val,(column,hz,n) in zip(vals,specs):
        assert len(val)==n and np.isfinite(val[column]).all()
        assert np.allclose(val['time_s'],np.arange(n)/hz,atol=5.1e-10,rtol=0)
    fig=plt.figure(figsize=(14,9),dpi=110,facecolor='#f6f8fb')
    put(fig,.035,.956,'中日同形词 · 真实 EEG 语料样例',22)
    put(fig,.965,.958,ident,13,ha='right',color='#5d6c7d')
    put(fig,.035,.887,case['word'],30)
    reading=' / '.join(case.get('dictionary_readings_hiragana',[]))
    put(fig,.19,.897,'日语分词词典读音：'+reading,14)
    put(fig,.19,.868,'同形不保证同义；读音不是本试次的发音测量',11,color='#5d6c7d')
    sentences=[case['chinese']['text'],case['japanese']['text']]
    captions=[f"Chisco · sub-01 · run-{case['chinese']['run']} · 想象言语 · Cz · 1000 Hz",
              f"NEMAR on007808 · sub-01 · {case['japanese']['session']} · covert · EEG001 · 1200 Hz"]
    rectangles=[(.085,.536,.88,.19),(.085,.235,.88,.19)]
    for i,(val,spec,rect,sentence,caption) in enumerate(zip(vals,specs,rectangles,sentences,captions)):
        column,hz,n=spec
        prefix='中文原句：' if i==0 else '日语作者 ASR 标签：'
        put(fig,.04,rect[1]+rect[3]+.078,wrap(prefix+sentence),14,COLORS[i],va='top')
        put(fig,.04,rect[1]+rect[3]+.023,caption,10,color='#5d6c7d')
        ax=fig.add_axes(rect,facecolor='white')
        t,y=val['time_s'],val[column]
        ax.plot(t,y,color=COLORS[i],linewidth=.55)
        low,high=float(y.min()),float(y.max()); pad=max((high-low)*.08,.5)
        ax.set(xlim=(0,3),ylim=(low-pad,high+pad),ylabel='µV')
        ax.set_xticks(np.arange(0,3.01,.5))
        ax.yaxis.set_major_locator(MaxNLocator(4))
        fmt=ScalarFormatter(useOffset=False);fmt.set_scientific(False)
        ax.yaxis.set_major_formatter(fmt)
        ax.tick_params(labelsize=10,colors='#5d6c7d')
        ax.grid(color='#e0e7ee',linewidth=.6)
        for spine in ax.spines.values():spine.set_color('#cfdae5')
        stats.append({'channel':column,'plotted_points':n,'sampling_hz':hz,
                      'source_min_uV':low,'source_max_uV':high,
                      'axis_limits_uV':[low-pad,high+pad]})
    put(fig,.965,.187,'相对各自任务起点 / s；不是目标词出现时刻',11,ha='right')
    put(fig,.035,.132,'不同整句、被试、设备、参考和电极；各自纵轴保留真实微伏数值。',12)
    put(fig,.035,.097,'未增加滤波、去基线、平均、归一化或重采样；保留直流偏移与可能的伪迹。',12)
    put(fig,.035,.061,'日语 ASR 未经听音核对。此图用于数据定位和流程示例，不能证明文字系统或语言效应。',12)
    out=ROOT/'comparisons'/ident;out.mkdir(parents=True,exist_ok=True)
    files=[]
    for suffix in ('png','svg'):
        path=out/f'comparison.{suffix}';fig.savefig(path,facecolor=fig.get_facecolor())
        files.append({'path':str(path.relative_to(ROOT)),'bytes':path.stat().st_size,'sha256':sha(path)})
    plt.close(fig)
    result={'case_id':ident,'word':case['word'],'state':'rendered',
            'input_csvs':[{'path':str(p.relative_to(ROOT)),'sha256':sha(p)} for p in paths],
            'display_selection':'Cz and EEG001 fixed before waveform acquisition',
            'native_sample_statistics':stats,'files':files,
            'added_processing':False,'matched_experiment':False}
    (out/'render-manifest.json').write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n')
    return result

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--workers',type=int,default=3)
    args=parser.parse_args()
    cases=json.loads((ROOT/'catalog/pairing/cases.json').read_text())
    records=[]
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        jobs={pool.submit(render,c):c['case_id'] for c in cases}
        for job in as_completed(jobs):
            try: records.append(job.result())
            except Exception as e:records.append({'case_id':jobs[job],'state':'failed','error':str(e)})
            if len(records)%25==0:print('render checked',len(records),flush=True)
    records.sort(key=lambda r:r['case_id'])
    result={'rendered':sum(r['state']=='rendered' for r in records),
            'failed':sum(r['state']=='failed' for r in records),'records':records}
    (ROOT/'comparisons').mkdir(exist_ok=True)
    (ROOT/'comparisons/render-status.json').write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n')
    print({k:v for k,v in result.items() if k!='records'},flush=True)
    if result['failed']:raise SystemExit(1)

if __name__=='__main__':main()
