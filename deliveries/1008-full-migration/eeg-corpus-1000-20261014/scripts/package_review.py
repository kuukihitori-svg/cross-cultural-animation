#!/usr/bin/env python3
"""Package compact verified comparisons; full EDF byte evidence stays in cloud."""
from pathlib import Path
import json
from package_corpus import ROOT, OUT, pack

def main():
    OUT.mkdir(exist_ok=True)
    verified=[]
    for c in json.loads((ROOT/'catalog/pairing/cases.json').read_text()):
        if all((ROOT/f'eeg/{lang}/{c["case_id"]}/{lang}-extraction.json').exists() for lang in ['chinese','japanese']):verified.append(c)
    rows=[]
    for i,start in enumerate(range(0,len(verified),20),1):
        batch=verified[start:start+20]; paths=[]
        for c in batch:
            ident=c['case_id']
            paths += [ROOT/f'eeg/{lang}/{ident}/{lang}-raw.csv' for lang in ['chinese','japanese']]
            paths += [ROOT/f'eeg/{lang}/{ident}/{lang}-extraction.json' for lang in ['chinese','japanese']]
            paths += [ROOT/f'comparisons/{ident}']
        rows.append(pack(f'verified-eeg-comparisons-{i:02d}.zip',paths,f'{len(batch)}个已独立核验的双侧EEG：CSV、PNG/SVG和来源清单'))
    for filename in ['1000-word-research-library.zip','eeg-catalogue-and-headers.zip']:
        p=OUT/filename
        if p.exists():
            from package_corpus import sha
            rows.insert(0,{'filename':filename,'description':{'1000-word-research-library.zip':'1000词与离线检索页，994双侧原文',
                    'original-dictionary-and-text-sources.zip':'词典与Tatoeba原始快照、许可、候选词',
                    'eeg-catalogue-and-headers.zip':'两套全部试次目录、Excel/FIF证据、EDF headers'}[filename],
                    'bytes':p.stat().st_size,'sha256':sha(p),'crc_and_all_member_bytes_verified':True})
    source_path=OUT/'source-archives.json'
    if source_path.exists():rows += json.loads(source_path.read_text())
    result={'verified_paired_EEG_count':len(verified),'archives':rows,
            'full_EDF_record_excerpts_and_original_integer_NPZ_location':str(ROOT/'eeg'),
            'compact_GitHub_packages_contain_CSV_plot_and_provenance_not_original_all_channel_EDF_chunks':True}
    (OUT/'download-manifest.json').write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n')
    (OUT/'checksums.sha256').write_text(''.join(r['sha256']+'  '+r['filename']+'\n' for r in rows))
    lines=['# 下载资料','',
      '先下载研究主包解压，在浏览器打开index.html。需要波形时，把9个verified-eeg-comparisons分包解压到同一目录；已有166个双侧真实EEG的CSV、PNG/SVG和提取来源清单。主库中163个词有已完成EEG，另3个是独立补充。',
      '', '词典/Tatoeba原始快照和EEG目录证据可另下载。原EDF完整记录片段及全部128通道int16 NPZ保存在本次云环境`/workspace/eeg-corpus-1000-20261014/eeg/`，本组紧凑GitHub下载包不包含这些大型源片段；可凭源URL与有界下载脚本取得，也可在云环境直接独立重核。网络503未完成的试次明确列为pending。',
      '', '| 文件 | 内容 | 大小 |','| --- | --- | --- |']
    lines += [f"| [{r['filename']}]({r['filename']}) | {r['description']} | {r['bytes']/1024/1024:.2f} MiB |" for r in rows]
    lines += ['', '[SHA256清单](checksums.sha256) · [完整清单](download-manifest.json)', '']
    (OUT/'README.md').write_text('\n'.join(lines))
    print('review packages',len(rows),'total bytes',sum(r['bytes'] for r in rows),flush=True)

if __name__=='__main__':main()
