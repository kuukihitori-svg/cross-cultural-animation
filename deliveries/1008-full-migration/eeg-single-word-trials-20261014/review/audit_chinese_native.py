"""Independently verify Chinese samples against original Curry byte excerpts.

Uses no MNE reader or extraction helper. Original trigger samples, calibration,
CSV and NPZ values are checked separately from code-derived word labels.
"""
from pathlib import Path
import csv
import hashlib
import json
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
CN = ROOT / 'chinese-single-word'
OUT = CN / 'extracted'
manifest = json.loads((OUT / 'manifest.json').read_text())
checks = []
with np.load(OUT / manifest['npz_file'], allow_pickle=False) as pack:
    assert pack['data_uV'].shape == (30, 64, 1000)
    assert pack['data_uV'].dtype == np.dtype('float32')
    assert len(set(pack['native_start_samples_0based'].tolist())) == 30
    names = pack['channel_names'].tolist()
    assert names == [r['name'] for r in csv.DictReader((CN / 'source/channels.tsv').open(), delimiter='\t')][:64]
    for i, trial in enumerate(manifest['trials']):
        blob = (CN / trial['range_file']).read_bytes()
        assert hashlib.sha256(blob).hexdigest() == trial['range_sha256']
        start = trial['native_start_sample_0based']
        before = start - trial['source_range_first_sample_0based']
        source = np.frombuffer(blob, dtype='<f4').reshape(-1, 65)
        assert before == 8 and source.shape == (1008, 65)
        assert len(blob) == trial['range_bytes'] == 1008 * 65 * 4
        byte_start = trial['source_range_first_sample_0based'] * 65 * 4
        byte_end = trial['source_range_stop_sample_exclusive_0based'] * 65 * 4 - 1
        assert trial['range_header'] == f'bytes={byte_start}-{byte_end}'
        assert trial['server_content_range'] == f'bytes {byte_start}-{byte_end}/{manifest["source_cdt_bytes"]}'
        trigger = source[:, 64]
        assert np.all(trigger[:before] == 65280)
        assert trigger[before] == 65280 + trial['event_type']
        expected = source[before:before + 1000, :64].T
        assert np.array_equal(expected, pack['data_uV'][i])
        assert np.array_equal(expected.astype('float64') * 1e-6, pack['data_V'][i])
        assert int(pack['numeric_event_types'][i]) == trial['event_type']
        assert int(pack['native_start_samples_0based'][i]) == start
        assert trial['native_stop_sample_exclusive_0based'] == start + 1000
        rows = list(csv.DictReader((OUT / trial['csv_file']).open()))
        assert len(rows) == 1000
        assert [int(r['native_sample_0based']) for r in rows] == list(range(start, start + 1000))
        for channel in ['FZ', 'C3', 'C4']:
            roundtrip = np.array([float(r[channel + '_uV']) for r in rows], dtype='float32')
            assert np.array_equal(roundtrip, expected[names.index(channel)])
        assert np.allclose([float(r['relative_time_s']) for r in rows], np.arange(1000) / 1000, rtol=0, atol=1e-15)
        assert np.allclose([float(r['source_time_s']) for r in rows], (np.arange(1000) + start) / 1000, rtol=0, atol=1e-12)
        checks.append({'event_type': trial['event_type'], 'curry_trial_1based': trial['curry_trial_1based'],
                       'start_sample_zero_based': start, 'trigger_rising_edge_verified': True,
                       'all_64_channels_exact_match_original_curry': True, 'csv_three_channels_exact': True,
                       'samples_per_channel': 1000, 'word_label_is_code_derived': True})
counts = {str(t): sum(c['event_type'] == t for c in checks) for t in range(1, 11)}
assert all(n == 3 for n in counts.values())
result = {'passed': True, 'method': 'Independent little-endian float32 decoding of original Curry SAMP byte excerpts; no extraction helper/MNE used',
          'trials': 30, 'eeg_values_exactly_verified': 30 * 64 * 1000,
          'csv_values_exactly_verified': 30 * 3 * 1000, 'counts_per_original_event_type': counts,
          'original_trigger_verified_for_all_trials': True, 'word_labels_independently_logged': False,
          'code_derived_label_limitation_preserved': True, 'checks': checks}
(ROOT / 'review/chinese-independent-audit.json').write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n')
print(json.dumps({k: v for k, v in result.items() if k != 'checks'}, ensure_ascii=False))
