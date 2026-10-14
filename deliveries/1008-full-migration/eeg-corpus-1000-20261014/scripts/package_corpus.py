#!/usr/bin/env python3
"""Make bounded ZIPs; archive byte equality and CRC are verified before publishing."""
from pathlib import Path
import json
import hashlib
import zipfile
import csv

ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'downloads'
LIMIT=80*1024*1024

def sha(path):
    h=hashlib.sha256()
    with path.open('rb') as f:
        for b in iter(lambda:f.read(1024*1024),b''):h.update(b)
    return h.hexdigest()

def files(roots):
    result=set()
    for p in roots:
        if p.is_file():result.add(p)
        elif p.is_dir():
            result.update(x for x in p.rglob('*') if x.is_file() and '__pycache__' not in x.parts and x.suffix!='.pyc' and 'http-cache' not in x.parts)
    return sorted(result)

def pack(name,paths,description):
    paths=files(paths);target=OUT/name
    with zipfile.ZipFile(target,'w',compression=zipfile.ZIP_DEFLATED,compresslevel=6) as z:
        for p in paths:
            info=zipfile.ZipInfo(str(p.relative_to(ROOT)),date_time=(2026,10,14,0,0,0))
            info.compress_type=zipfile.ZIP_DEFLATED;info.external_attr=0o100644<<16
            z.writestr(info,p.read_bytes(),compress_type=zipfile.ZIP_DEFLATED,compresslevel=6)
    if target.stat().st_size>LIMIT:raise ValueError('archive too large: '+name)
    with zipfile.ZipFile(target) as z:
        assert z.testzip() is None
        assert z.namelist()==[str(p.relative_to(ROOT)) for p in paths]
        for p in paths:assert hashlib.sha256(z.read(str(p.relative_to(ROOT)))).hexdigest()==sha(p)
    print(name,target.stat().st_size,flush=True)
    return {'filename':name,'description':description,'bytes':target.stat().st_size,
            'sha256':sha(target),'members':len(paths),'crc_and_all_member_bytes_verified':True}

def main():
    OUT.mkdir(exist_ok=True)
    summary=json.loads((ROOT/'corpus-summary.json').read_text())
    mainfiles=[ROOT/x for x in ['README.md','index.html','groups-1000.json','groups-1000.csv','corpus-summary.json','eeg-supplementary-cases.json','requirements.txt','scripts','audit',
      'lexicon/README.md','lexicon/LICENSE-ATTRIBUTION.txt','lexicon/selected-1000.json','lexicon/selected-1000.csv','lexicon/summary.json','lexicon/independent-audit.json','lexicon/audit_lexicon.py','lexicon/meaning-difference-exploration.json','lexicon/meaning-difference-exploration.csv','lexicon/required-wordlist.txt','lexicon/eeg-preferred-wordlist.txt','lexicon/meaning-difference-exploration-wordlist.txt','lexicon/sources/source-manifest.json','lexicon/sources/mdbg-license.html','lexicon/sources/edrdg-license.html',
      'text-examples/README.md','text-examples/selected-examples.json','text-examples/selected-examples.csv','text-examples/selected-examples-summary.json','text-examples/selected-1000-summary.json','text-examples/source/download-manifest.json','text-examples/source/terms_of_use.html','text-examples/source/downloads.html','catalog/pairing','eeg/chinese-extraction-status.json','eeg/japanese-extraction-status.json','eeg/chinese/network-health-probe.json','eeg/japanese/network-failures-diagnostic.json','comparisons/render-status.json']]
    records=[pack('1000-word-research-library.zip',mainfiles,'1000词、994双侧原文、离线检索页、读音释义与来源；EEG文件另下载')]
    records.append(pack('original-dictionary-and-text-sources.zip',[ROOT/'lexicon/sources',ROOT/'text-examples/source',ROOT/'lexicon/all-exact-matches.json',ROOT/'lexicon/all-exact-matches.csv',ROOT/'text-examples/both-sentence-wordlist.txt'],'双词典与Tatoeba原始快照、17859候选和许可原文'))
    records.append(pack('eeg-catalogue-and-headers.zip',[ROOT/'catalog',ROOT/'eeg/japanese/source-recordings'],'两套全目录、Excel/FIF证据、EDF headers和372固定身份清单'))
    cases=json.loads((ROOT/'catalog/pairing/cases.json').read_text())
    for index,start in enumerate(range(0,len(cases),20),1):
        batch=cases[start:start+20];roots=[]
        for c in batch:
            ident=c['case_id']
            roots.extend([ROOT/f'eeg/chinese/{ident}',ROOT/f'eeg/japanese/{ident}',ROOT/f'comparisons/{ident}'])
        records.append(pack(f'eeg-data-part-{index:02d}.zip',roots,f"EEG及图 {batch[0]['case_id']}–{batch[-1]['case_id']}，仅含已取得的侧；状态见审计"))
    manifest={'summary':summary,'archives':records,'all_archives_below_80_MiB':True,
              'zip_paths_are_relative_to_delivery_root':True,'EEG_acquisition_complete':False}
    (OUT/'download-manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2)+'\n')
    with (OUT/'checksums.sha256').open('w') as f:
        for r in records:f.write(r['sha256']+'  '+r['filename']+'\n')
    lines=['# 下载资料','',
      '每个ZIP均已做CRC及解压后逐文件SHA检查；文件均小于80MiB。先解压研究主包，再按需要将来源包、EEG目录包及波形分包解压到同一目录。检索页直接用浏览器打开，不需要联网服务。',
      '', '1000词与994双侧文本已经完成。双侧真实EEG实际完成166对；分包内也保留单侧成功数据与缺失状态，不能把372预选词误记为372已完成对照。',
      '', '| 文件 | 内容 | 大小 |','| --- | --- | --- |']
    lines += [f"| [{r['filename']}]({r['filename']}) | {r['description']} | {r['bytes']/1024/1024:.2f} MiB |" for r in records]
    lines += ['', '[SHA256清单](checksums.sha256) · [文件及核验清单](download-manifest.json)', '']
    (OUT/'README.md').write_text('\n'.join(lines))

if __name__=='__main__':main()
