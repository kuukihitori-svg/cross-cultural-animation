#!/usr/bin/env python3
"""Offline re-decode saved actual EDF bytes without importing the extractor."""
import csv
import hashlib
import json
import math
import re
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def check_response(path):
    proof = json.loads(path.with_suffix(path.suffix + '.response.json').read_text())
    assert proof['sha256'] == sha(path)
    assert proof['bytes_read'] == path.stat().st_size
    if proof['range_requested'] is not None:
        requested = tuple(map(int, re.fullmatch(r'bytes=(\d+)-(\d+)', proof['range_requested']).groups()))
        actual = tuple(map(int, re.fullmatch(r'bytes (\d+)-(\d+)/(\d+)', proof['content_range']).groups()))
        assert proof['status'] == 206 and requested == actual[:2]
        assert actual[1] - actual[0] + 1 == path.stat().st_size
    else:
        assert proof['status'] == 200
    return proof


def audit(candidate):
    base = ROOT / 'japanese' / (candidate['id'] + '-' + candidate['shared_word'])
    source = ROOT / 'japanese/source-records' / candidate['japanese_recording']
    m = json.loads((base / 'japanese-extraction.json').read_text())
    response_files = [source / n for n in ('events.tsv', 'eeg.json', 'channels.tsv', 'header.range.bin')]
    response_files.append(base / 'source-record-range.bin')
    proofs = [check_response(p) for p in response_files]
    with (source / 'events.tsv').open() as stream:
        rows = list(csv.DictReader(stream, delimiter='\t'))
    matches = [r for r in rows if r['trial_type'] == 'covert'
               and int(r['sample']) == candidate['japanese_sample']
               and r['value'] == candidate['japanese_ASR_label']]
    assert len(matches) == 1 and float(matches[0]['duration']) == 5
    assert rows.index(matches[0]) + 2 == candidate['japanese_event_line']
    assert matches[0] == m['event_original_row']
    assert json.loads((source / 'eeg.json').read_text())['SamplingFrequency'] == 1200
    h = (source / 'header.range.bin').read_bytes()
    n = int(h[252:256])
    hbytes = int(h[184:192])
    duration = float(h[244:252])
    assert h[192:236].decode().strip().startswith('EDF+C')
    assert hbytes == 256 * (n + 1)
    def field(offset, width):
        return [h[offset + i * width:offset + (i + 1) * width].decode().strip() for i in range(n)]
    labels = field(256, 16)
    # Independently use the standard EDF grouped-field offsets.
    units = field(256 + 96*n, 8)
    pmin = np.array(list(map(float, field(256 + 104*n, 8))))
    pmax = np.array(list(map(float, field(256 + 112*n, 8))))
    dmin = np.array(list(map(int, field(256 + 120*n, 8))))
    dmax = np.array(list(map(int, field(256 + 128*n, 8))))
    samples = np.array(list(map(int, field(256 + 216*n, 8))))
    indices = np.array([labels.index(f'EEG{i:03d}') for i in range(1, 129)])
    assert np.all(samples[indices] / duration == 1200)
    assert all(units[i] == 'uV' for i in indices)
    offsets = np.concatenate(([0], np.cumsum(samples[:-1]))) * 2
    record_bytes = int(samples.sum() * 2)
    sample = candidate['japanese_sample']
    spr = int(samples[indices[0]])
    first, last = sample // spr, (sample + 3599) // spr
    raw = (base / 'source-record-range.bin').read_bytes()
    assert len(raw) == (last-first+1)*record_bytes
    assert m['source_range_start_byte'] == hbytes + first * record_bytes
    assert m['source_range_end_byte'] == hbytes + (last+1)*record_bytes-1
    integers = []
    for index in indices:
        chunks = [np.frombuffer(raw, dtype='<i2', count=int(samples[index]),
                  offset=k*record_bytes+int(offsets[index])) for k in range(last-first+1)]
        combined = np.concatenate(chunks)
        start = sample-first*spr
        integers.append(combined[start:start+3600])
    integers = np.stack(integers)
    gains = (pmax[indices]-pmin[indices])/(dmax[indices]-dmin[indices])
    physical = (integers.astype(float)-dmin[indices,None])*gains[:,None]+pmin[indices,None]
    npz = np.load(base / 'japanese-all128.npz', allow_pickle=False)
    assert integers.shape == (128,3600) and integers.dtype == np.int16
    assert np.array_equal(integers, npz['raw_int16'])
    assert np.array_equal(physical, npz['physical_uV'])
    assert np.array_equal(gains, npz['gain_uV_per_count'])
    assert np.array_equal(np.arange(3600)/1200, npz['time_relative_s'])
    assert np.array_equal(np.arange(sample,sample+3600), npz['absolute_sample_indices'])
    assert str(npz['header_sha256']) == hashlib.sha256(h[:hbytes]).hexdigest()
    csv_data = np.loadtxt(base / 'japanese-raw.csv', delimiter=',', skiprows=1)
    assert csv_data.shape == (3600,4)
    assert np.max(np.abs(csv_data[:,0]-np.arange(3600)/1200)) < 5.1e-13
    csv_error = float(np.max(np.abs(csv_data[:,1:].T-physical[[0,63,127]])))
    assert csv_error < 5.3e-10
    ann = labels.index('EDF Annotations')
    tal = []
    for k in range(last-first+1):
        a = k*record_bytes+int(offsets[ann])
        b = raw[a:a+int(samples[ann])*2]
        keepers = []
        for chunk in b.split(b'\0'):
            parts = chunk.split(b'\x14')
            if len(parts) >= 3 and all(p == b'' for p in parts[1:]):
                keepers.append(float(parts[0].split(b'\x15')[0]))
        assert keepers and abs(keepers[0]-(first+k)*duration) < 1e-6
        tal.append(keepers[0])
    assert tal == m['EDF_C_record_timekeepers_seconds']
    for name, details in m['files'].items():
        assert sha(base/name) == details['sha256'] and (base/name).stat().st_size == details['bytes']
    return {'id':candidate['id'],'shared_word':candidate['shared_word'],'status':'PASS',
            'exact_original_sample':sample,'exact_source_event_line':candidate['japanese_event_line'],
            'raw_integer_values_checked':128*3600,'physical_values_checked':128*3600,
            'csv_channel_values_checked':3*3600,'csv_max_rounding_error_uV':csv_error,
            'CSV_gains_uV_per_count':dict(zip(('EEG001','EEG064','EEG128'),gains[[0,63,127]].tolist())),
            'EDF_C_timekeepers':tal,'source_http_response_checks':len(proofs)}


def main():
    candidates = json.loads((ROOT/'candidates.json').read_text())['candidates']
    results = [audit(c) for c in candidates]
    output = {'status':'PASS','offline_only':True,'source_files_modified_or_downloaded':False,
              'extractor_not_imported':True,'example_count':len(results),
              'total_raw_integer_values_checked':sum(r['raw_integer_values_checked'] for r in results),
              'total_physical_values_checked':sum(r['physical_values_checked'] for r in results),
              'total_csv_values_checked':sum(r['csv_channel_values_checked'] for r in results),
              'examples':results,'scope':'Saved actual source bytes, physical calibration, timing and serialization only; no language-effect statistical claim'}
    (ROOT/'japanese/audit-independent.json').write_text(json.dumps(output,ensure_ascii=False,indent=2)+'\n')
    print(json.dumps({k:v for k,v in output.items() if k!='examples'},ensure_ascii=False))


if __name__ == '__main__':
    main()
