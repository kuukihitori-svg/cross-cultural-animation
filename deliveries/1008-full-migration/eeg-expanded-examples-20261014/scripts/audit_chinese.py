#!/usr/bin/env python3
"""Offline independent audit of actual Chisco bytes; imports no extractor."""
from __future__ import annotations
import hashlib
import json
import re
import struct
import zipfile
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
BASE = ROOT / 'chinese'
LABELS = ('Fz', 'Cz', 'C3', 'C4')


def digest(data):
    return hashlib.sha256(data).hexdigest()


class SourceCache:
    def __init__(self):
        self.entries = json.loads((BASE/'source-evidence/acquisition-manifest.json').read_text())
        self.loaded = {}
        self.used = set()

    def body(self, entry):
        filename = entry['cache_file']
        path = BASE/'source-evidence/http-cache'/filename
        if filename not in self.loaded:
            data = path.read_bytes()
            assert len(data) == entry['bytes'] and digest(data) == entry['sha256'], path
            if entry['byte_start'] is None:
                assert entry['response_status'] == 200
            else:
                match = re.fullmatch(r'bytes (\d+)-(\d+)/(\d+)', entry['content_range'])
                assert match and entry['response_status'] == 206
                start, end, size = map(int, match.groups())
                assert start == entry['byte_start'] and end == entry['byte_end_inclusive']
                assert end-start+1 == len(data) and end < size
            self.loaded[filename] = data
        self.used.add(filename)
        return self.loaded[filename]

    def read(self, url, offset, length):
        matches = [e for e in self.entries if e['url'] == url and e['byte_start'] is not None
                   and e['byte_start'] <= offset and e['byte_end_inclusive'] >= offset+length-1]
        assert matches, (url, offset, length, 'No actual cached source range')
        e = min(matches, key=lambda x:x['bytes'])
        data = self.body(e)
        start = offset-e['byte_start']
        return data[start:start+length], e['cache_file']

    def verify_whole(self, url, data):
        matches = [e for e in self.entries if e['url'] == url and e['byte_start'] is None]
        assert any(self.body(e) == data for e in matches), (url, 'Whole small source bytes do not match')


def edf_header(raw):
    assert raw[:8].strip() == b'0'
    n, size = int(raw[252:256]), int(raw[184:192])
    duration = float(raw[244:252])
    assert size == 256*(n+1) and len(raw) == size
    def fields(offset, width):
        return [raw[offset+i*width:offset+(i+1)*width].decode('ascii').strip() for i in range(n)]
    labels = fields(256, 16)
    units = fields(256+96*n, 8)
    pmin = np.array(list(map(float, fields(256+104*n, 8))))
    pmax = np.array(list(map(float, fields(256+112*n, 8))))
    dmin = np.array(list(map(int, fields(256+120*n, 8))))
    dmax = np.array(list(map(int, fields(256+128*n, 8))))
    samples = np.array(list(map(int, fields(256+216*n, 8))))
    offsets = np.concatenate(([0],np.cumsum(samples[:-1])))*2
    assert len(set(labels)) == n and np.all(samples > 0) and np.all(dmax > dmin)
    return dict(labels=labels, units=units, pmin=pmin, pmax=pmax, dmin=dmin, dmax=dmax,
                samples=samples, offsets=offsets, record_bytes=int(samples.sum()*2),
                size=size, duration=duration, EDF_C=raw[192:236].decode().strip().startswith('EDF+C'))


def excel_column_a(path):
    ns={'m':'http://schemas.openxmlformats.org/spreadsheetml/2006/main'}
    with zipfile.ZipFile(path) as z:
        shared=[]
        if 'xl/sharedStrings.xml' in z.namelist():
            shared=[''.join(s.itertext()) for s in ET.fromstring(z.read('xl/sharedStrings.xml')).findall('m:si',ns)]
        workbook=ET.fromstring(z.read('xl/workbook.xml'))
        sheet=workbook.find('m:sheets/m:sheet',ns)
        rid=sheet.attrib['{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id']
        rels=ET.fromstring(z.read('xl/_rels/workbook.xml.rels'))
        target=next(r.attrib['Target'] for r in rels if r.attrib['Id']==rid)
        sheet_path=target.lstrip('/') if target.startswith('/') else str(PurePosixPath('xl')/target)
        doc=ET.fromstring(z.read(sheet_path))
        cells={}
        for c in doc.findall('.//m:sheetData/m:row/m:c',ns):
            if not re.fullmatch(r'A\d+',c.attrib['r']):
                continue
            v=c.find('m:v',ns)
            if c.attrib.get('t')=='s':
                value=shared[int(v.text)]
            elif c.attrib.get('t')=='inlineStr':
                value=''.join(x.text or '' for x in c.findall('.//m:t',ns))
            else:
                value=v.text if v is not None else ''
            cells[c.attrib['r']]=value
        assert cells.get('A1')=='句子', (path,'Actual stimulus header differs')
        return cells, sheet_path


def fif_tags(cache,url):
    """Walk real big-endian FIFF headers, skipping uncached epoch data payload."""
    tags=[];offset=0;blocks=[];seen=set()
    while True:
        assert offset not in seen
        seen.add(offset)
        header,_=cache.read(url,offset,16)
        kind,typ,size,next_tag=struct.unpack('>iiii',header)
        assert size >= 0
        tag=dict(offset=offset,kind=kind,type=typ,size=size,blocks=list(blocks))
        wanted=(kind in (104,105,201,208,209,3561,3800)
                or (kind==206 and blocks and blocks[-1]==3811))
        if wanted:
            tag['payload'],tag['cache_file']=cache.read(url,offset+16,size)
        tags.append(tag)
        if kind==104:
            blocks.append(struct.unpack('>i',tag['payload'])[0])
        elif kind==105:
            assert blocks and blocks.pop()==struct.unpack('>i',tag['payload'])[0]
        if next_tag==-1:
            break
        offset=next_tag if next_tag>0 else offset+16+size
    assert not blocks
    return tags


def official_mapping(cache,run,m):
    identity=json.loads((run/'official-fif-metadata-selection-events.json').read_text())['source_identity']
    url='https://s3.amazonaws.com/openneuro.org/ds005170/'+identity['path']
    tags=fif_tags(cache,url)
    def one(kind,condition=lambda t:True):
        choices=[t for t in tags if t['kind']==kind and condition(t)]
        assert len(choices)==1,(kind,len(choices))
        return choices[0]
    sf=one(201);first=one(208);last=one(209);sel=one(3800);events=one(3561)
    metadata=one(206,lambda t:t['blocks'] and t['blocks'][-1]==3811)
    frequency=struct.unpack('>f',sf['payload'])[0]
    first_sample=struct.unpack('>i',first['payload'])[0]
    last_sample=struct.unpack('>i',last['payload'])[0]
    assert (frequency,first_sample,last_sample)==(500.0,2500,4150)
    selection=np.frombuffer(sel['payload'],dtype='>i4').astype(int)
    triples=np.frombuffer(events['payload'],dtype='>i4').reshape(-1,3).astype(int)
    rows=json.loads(metadata['payload'].decode('utf-8'))
    assert len(rows)==len(selection)==len(triples)
    runnum=int(run.name.removeprefix('run-'))
    stimulus=run/'stimuli.xlsx'
    cache.verify_whole(f'https://s3.amazonaws.com/openneuro.org/ds005170/textdataset/split_data_{runnum}.xlsx',stimulus.read_bytes())
    cells,sheet=excel_column_a(stimulus)
    assert all(row['Word']==cells[f'A{int(original)+2}'] for row,original in zip(rows,selection))
    chosen=m['selected_source_trial'];k=chosen['retained_epoch_zero']
    assert int(selection[k])==chosen['original_trial_zero']
    assert rows[k]['Word']==m['original_chinese_text']==chosen['text']
    assert cells[f'A{int(selection[k])+2}']==m['original_chinese_text']
    assert int(selection[k])+2==chosen['excel_row_one_based']
    assert triples[k].tolist()==chosen['official_event']
    fields={str(t['kind'])+'@'+str(t['offset']):{
                'payload_sha256':digest(t['payload']),'cache_file':t['cache_file'],
                'actual_source_payload_offset':t['offset']+16,'actual_bytes':t['size']}
            for t in (sf,first,last,sel,events,metadata)}
    return int(triples[k,0]),dict(run=runnum,retained_epoch_zero=k,
                original_trial_zero=int(selection[k]),excel_cell=f'A{int(selection[k])+2}',
                xlsx_XML_sheet=sheet,all_retained_rows_independently_checked=len(rows),
                FIF_source_URL=url,actual_FIFF_fields=fields)


def audit(candidate,cache):
    group=BASE/(candidate['id']+'-'+candidate['shared_word'])
    m=json.loads((group/'chinese-extraction.json').read_text())
    assert m['original_chinese_text']==candidate['chinese_text']
    assert candidate['shared_word'] in candidate['chinese_text']
    run=BASE/m['run_evidence_relative']
    raw_header=(run/'edf-header.bin').read_bytes()
    h=edf_header(raw_header)
    edf_url='https://s3.amazonaws.com/openneuro.org/ds005170/'+m['edf_path']
    actual,headercache=cache.read(edf_url,0,len(raw_header))
    assert actual==raw_header
    event500,mapping=official_mapping(cache,run,m)
    trigger=h['labels'].index('Trigger')
    assert h['samples'][trigger]/h['duration']==1000
    trigger_points={}
    trigger_paths=[]
    for path in sorted((group/'source-evidence').glob('actual-trigger-record-*-samples-*.bin')):
        match=re.fullmatch(r'actual-trigger-record-(\d+)-samples-(\d+)-(\d+)\.bin',path.name)
        record,start,end=map(int,match.groups())
        data=path.read_bytes()
        offset=h['size']+record*h['record_bytes']+int(h['offsets'][trigger])+2*start
        actual,cachename=cache.read(edf_url,offset,2*(end-start+1))
        assert actual==data
        values=np.frombuffer(data,dtype='<i2').astype(float)
        physical=(values-h['dmin'][trigger])*(h['pmax'][trigger]-h['pmin'][trigger])/(h['dmax'][trigger]-h['dmin'][trigger])+h['pmin'][trigger]
        for j,value in enumerate(physical):
            index=record*int(h['samples'][trigger])+start+j
            assert index not in trigger_points
            trigger_points[index]=value
        trigger_paths.append(dict(file=str(path.relative_to(ROOT)),source_byte_offset=offset,
                                  source_cache=cachename,sha256=digest(data)))
    ordered=sorted(trigger_points)
    assert ordered==list(range(ordered[0],ordered[-1]+1))
    edges=[i for i in ordered[1:] if abs(trigger_points[i-1]-65280)<1e-6 and abs(trigger_points[i]-65380)<1e-6]
    assert len(edges)==1
    native=edges[0]
    delta=event500/500-native/1000
    assert abs(delta)<=0.0010001 and native==m['actual_trial_trigger_sample_1000hz']
    onset=native+5000
    assert onset==m['imagery_start_sample'] and m['imagery_delay_s']==5
    ex=m['imagery_full_record_excerpt'];path=group/'source-evidence'/ex['file']
    data=path.read_bytes()
    assert digest(data)==ex['sha256']
    assert h['EDF_C']
    indices=[h['labels'].index(label) for label in LABELS]
    spr=int(h['samples'][indices[0]])
    assert all(h['samples'][i]/h['duration']==1000 and h['units'][i]=='uV' for i in indices)
    first,last=onset//spr,(onset+2999)//spr
    source_offset=h['size']+first*h['record_bytes']
    actual,excerptcache=cache.read(edf_url,source_offset,(last-first+1)*h['record_bytes'])
    assert actual==data and len(data)==(last-first+1)*h['record_bytes']
    assert ex['byte_start']==source_offset and ex['byte_end_inclusive']==source_offset+len(data)-1
    integers=[]
    for i in indices:
        chunks=[np.frombuffer(data,dtype='<i2',count=int(h['samples'][i]),
                offset=k*h['record_bytes']+int(h['offsets'][i])) for k in range(last-first+1)]
        merged=np.concatenate(chunks);start=onset-first*spr
        integers.append(merged[start:start+3000])
    integers=np.stack(integers)
    gains=(h['pmax'][indices]-h['pmin'][indices])/(h['dmax'][indices]-h['dmin'][indices])
    physical=(integers.astype(float)-h['dmin'][indices,None])*gains[:,None]+h['pmin'][indices,None]
    csvpath=group/'chinese-raw.csv'
    assert digest(csvpath.read_bytes())==m['csv_sha256']
    assert csvpath.read_text().splitlines()[0]=='time_s,Fz_uV,Cz_uV,C3_uV,C4_uV'
    exported=np.loadtxt(csvpath,delimiter=',',skiprows=1)
    assert exported.shape==(3000,5)
    assert np.max(np.abs(exported[:,0]-np.arange(3000)/1000))<1e-12
    error=float(np.max(np.abs(exported[:,1:].T-physical)))
    assert error<5.3e-10 and np.isfinite(exported).all()
    ann=h['labels'].index('EDF Annotations');tal=[]
    for k in range(last-first+1):
        start=k*h['record_bytes']+int(h['offsets'][ann])
        record=data[start:start+2*int(h['samples'][ann])]
        times=[]
        for b in record.split(b'\0'):
            parts=b.split(b'\x14')
            if len(parts)>=3 and all(p==b'' for p in parts[1:]):
                times.append(float(parts[0].split(b'\x15')[0]))
        assert times and abs(times[0]-(first+k)*h['duration'])<1e-7
        tal.append(times[0])
    return dict(id=candidate['id'],shared_word=candidate['shared_word'],status='PASS',
                original_text=candidate['chinese_text'],native_trigger_sample=native,
                official_FIF_500hz_sample=event500,official_minus_native_seconds=delta,
                native_imagery_start_sample=onset,native_sampling_hz=1000,native_points=3000,
                CSV_values_independently_checked=12000,CSV_max_rounding_error_uV=error,
                channel_gains_uV_per_count=dict(zip(LABELS,gains.tolist())),
                actual_EDF_signal_count=len(h['labels']),actual_EDF_record_duration=h['duration'],
                actual_EDF_record_bytes=h['record_bytes'],EDF_C_timekeepers=tal,
                raw_header_path=str((run/'edf-header.bin').relative_to(ROOT)),header_cache=headercache,
                raw_excerpt_path=str(path.relative_to(ROOT)),excerpt_cache=excerptcache,
                native_trigger_actual_source_files=trigger_paths,official_metadata_mapping=mapping,
                current_candidate_text_is_retained=True)


def main():
    cache=SourceCache()
    candidates=json.loads((ROOT/'candidates.json').read_text())['candidates']
    results=[];failures=[]
    for c in candidates:
        try: results.append(audit(c,cache))
        except Exception as error:
            failures.append({'id':c['id'],'type':type(error).__name__,'message':str(error)})
    report=dict(status='PASS' if len(results)==10 and not failures else 'FAIL',
                created_at_utc=datetime.now(timezone.utc).isoformat(),offline_only=True,
                extractor_and_prior_audit_not_imported=True,source_files_modified_or_downloaded=False,
                example_count=len(results),CSV_values_independently_checked=sum(r['CSV_values_independently_checked'] for r in results),
                source_response_cache_files_validated=len(cache.used),examples=results,failures=failures,
                full_EDF_or_FIF_source_hash_verified=False,
                scope='Actual saved source bytes, native calibration, retained stimulus mapping and task timing; no language-effect statistical result')
    output=BASE/'audit-independent.json'
    output.write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n')
    print(json.dumps({k:v for k,v in report.items() if k!='examples'},ensure_ascii=False))
    if failures: raise SystemExit(1)


if __name__=='__main__':
    main()
