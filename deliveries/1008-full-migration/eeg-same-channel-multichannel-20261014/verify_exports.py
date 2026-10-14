from pathlib import Path
import csv
import hashlib
import json
import numpy as np

ROOT = Path(__file__).resolve().parent
manifest = json.loads((ROOT / 'manifest.json').read_text())
checked = 0
with np.load(ROOT / manifest['npz_file'], allow_pickle=False) as pack:
    names = pack['channel_names'].tolist()
    assert len(names) == 64 and pack['data_uV'].shape == (30, 64, 1000)
    assert hashlib.sha256((ROOT / manifest['npz_file']).read_bytes()).hexdigest() == manifest['npz_sha256']
    expected_header = ['relative_time_s', 'source_time_s', 'native_sample_0based'] + [n + '_uV' for n in names]
    for i, trial in enumerate(manifest['trials']):
        path = ROOT / trial['all64_csv_file']
        with path.open(encoding='utf-8-sig') as f:
            assert next(csv.reader(f)) == expected_header
        assert hashlib.sha256(path.read_bytes()).hexdigest() == trial['all64_csv_sha256']
        read = np.loadtxt(path, delimiter=',', skiprows=1, encoding='utf-8-sig')
        assert read.shape == (1000, 67)
        assert np.array_equal(read[:, 3:].T.astype('float32'), pack['data_uV'][i])
        expected_samples = np.arange(trial['sample'], trial['sample'] + 1000)
        assert np.array_equal(read[:, 2].astype('int64'), expected_samples)
        assert np.allclose(read[:, 1], expected_samples / 1000, rtol=0, atol=1e-12)
        assert np.allclose(read[:, 0], np.arange(1000) / 1000, rtol=0, atol=1e-15)
        checked += 64 * 1000
assert checked == 1920000
print(json.dumps({'passed': True, 'trials': 30, 'channels_per_trial': 64,
                  'exact_native_eeg_values_verified': checked, 'same_order_all_csvs': True}))
