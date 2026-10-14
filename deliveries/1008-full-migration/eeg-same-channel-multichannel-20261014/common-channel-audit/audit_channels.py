#!/usr/bin/env python3
"""Read-only source audit; does not rename, interpolate or extract EEG."""
from pathlib import Path
import csv
import hashlib
import io
import json
import re
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'common-channel-audit'
CN = OUT / 'source-snapshots/chinese'
JP = OUT / 'source-snapshots/color-word'
JP_STEM = 'sub-1_ses-20230529'

def rows(path):
    return list(csv.DictReader(io.StringIO(path.read_text()), delimiter='\t'))

def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def write_tsv(path, fields, data):
    with path.open('w', newline='') as stream:
        writer = csv.DictWriter(stream, fields, delimiter='\t', lineterminator='\n')
        writer.writeheader()
        writer.writerows(data)

cn_channels = rows(CN / 'channels.tsv')
dpo = (CN / 'S01.cdt.dpo').read_text(encoding='utf-8-sig')
cn_labels = re.search(r'LABELS START_LIST[^\n]*\n(.*?)LABELS END_LIST', dpo, re.S).group(1).split()
cn_xyz = [[float(x) for x in line.split()] for line in
          re.search(r'SENSORS START_LIST[^\n]*\n(.*?)SENSORS END_LIST', dpo, re.S).group(1).strip().splitlines()]
assert len(cn_labels) == len(cn_xyz) == 64
assert [r['name'] for r in cn_channels[:64]] == cn_labels
assert cn_channels[64]['name'] == 'TRIGGER'
cn_meta = json.loads((CN / 'task-imagined_speech_eeg.json').read_text())
cn_table = [dict(source_index_1based=i+1, name=label, x=pos[0], y=pos[1], z=pos[2],
                 coordinate_frame='Curry dpo SENSORS; axes/origin registration unverified',
                 coordinate_units='mm', mapping_basis='Original Curry sensor label; not renamed')
            for i, (label, pos) in enumerate(zip(cn_labels, cn_xyz))]
write_tsv(OUT / 'chinese-channel-identity.tsv', list(cn_table[0]), cn_table)

electrodes_path = JP / (JP_STEM + '_electrodes.tsv')
channels_path = JP / (JP_STEM + '_task-covert_acq-calibration_run-01_channels.tsv')
coords_path = JP / (JP_STEM + '_coordsystem.json')
jp_electrodes = rows(electrodes_path)
jp_channels = rows(channels_path)
jp_meta = json.loads((JP / (JP_STEM + '_task-covert_acq-calibration_run-01_eeg.json')).read_text())
jp_coords = json.loads(coords_path.read_text())
jp_eeg = [row for row in jp_channels if row['type'] == 'EEG']
assert len(jp_eeg) == len(jp_electrodes) == 128
assert [row['name'] for row in jp_eeg] == [row['name'] for row in jp_electrodes]
xml_path = OUT / 'author-source/bids/electrodes_uhd.xml'
xml_electrodes = ET.parse(xml_path).getroot().findall('Electrode')
xml_xyz = [[float(v) for v in row.findtext('./Positions/Subject/Head').split(',')]
           for row in xml_electrodes[:128]]
jp_table = [dict(source_index_1based=i+1, name=e['name'], status=ch['status'],
                 x=e['x'], y=e['y'], z=e['z'], coordinate_units=jp_coords['EEGCoordinateUnits'],
                 coordinate_frame=jp_coords['EEGCoordinateSystem'], standard_site='unverified',
                 mapping_basis='Original EEG number; author XML label empty')
            for i, (e, ch) in enumerate(zip(jp_electrodes, jp_eeg))]
write_tsv(OUT / 'color-word-channel-identity.tsv', list(jp_table[0]), jp_table)

tree = json.loads((OUT / 'source-tree.json').read_text())
tree_electrodes = [r for r in tree['tree'] if r['path'].endswith('_electrodes.tsv')]
named_intersection = sorted(set(cn_labels) & {r['name'] for r in jp_eeg})
# Do not compare coordinates from different, unregistered coordinate frames.
report = {
    'source_audit_only': True,
    'source_fixed_commit_ds007591': 'cf733a064bbd10827611c50647399d3761d2b196',
    'source_fixed_commit_author_code': '0d1726f291866d7da34041a89fdd4e01ecf6da63',
    'chinese_eeg_channel_count': 64,
    'chinese_non_eeg_trigger_rows': 1,
    'chinese_original_channel_names': cn_labels,
    'chinese_reference_as_declared': cn_meta['EEGReference'],
    'chinese_sampling_rate_hz': cn_meta['SamplingFrequency'],
    'chinese_dpo_coordinates_present': True,
    'chinese_coordinates_registration_to_japanese': 'absent; must not compare coordinate numbers as same frame',
    'japanese_candidate_eeg_channel_count': 128,
    'japanese_candidate_channel_names': [r['name'] for r in jp_eeg],
    'japanese_reference_as_declared': jp_meta['EEGReference'],
    'japanese_sampling_rate_hz': jp_meta['SamplingFrequency'],
    'japanese_bad_channels_as_declared': [r['name'] for r in jp_eeg if r['status']=='bad'],
    'japanese_coordinates_metadata': jp_coords,
    'japanese_coordinate_ranges_mm': {
        axis: [min(float(r[axis]) for r in jp_electrodes), max(float(r[axis]) for r in jp_electrodes)]
        for axis in ('x','y','z')
    },
    'author_xml_electrode_count': len(xml_electrodes),
    'author_xml_nonempty_labels': [r.findtext('Label') for r in xml_electrodes if r.findtext('Label')],
    'author_xml_tsv_max_rounding_difference_mm': max(abs(float(e[axis])-xyz[i])
        for e, xyz in zip(jp_electrodes, xml_xyz) for i,axis in enumerate(('x','y','z'))),
    'all_ds007591_electrode_tsv_file_count': len(tree_electrodes),
    'all_ds007591_electrode_tsv_unique_git_blobs': len({r['sha'] for r in tree_electrodes}),
    'named_eeg_channel_intersection': named_intersection,
    'verified_same_standard_site_pairs': [],
    'empty_intersection_interpretation': 'No verified correspondence; not proof that the actual arrays have zero spatial overlap.',
    'nearest_neighbor_mapping_performed': False,
    'interpolation_performed': False,
    'source_files_sha256': {str(f.relative_to(ROOT)): sha256(f) for f in [CN/'channels.tsv',CN/'S01.cdt.dpo',electrodes_path,channels_path,coords_path,xml_path]},
}
write_tsv(OUT/'verified-common-eeg-channels.tsv', ['chinese_original_name','candidate_original_name','standard_site','verification_source'], [])
(OUT/'channel-audit.json').write_text(json.dumps(report, ensure_ascii=False, indent=2)+'\n')
print(json.dumps({k:report[k] for k in ['chinese_eeg_channel_count','japanese_candidate_eeg_channel_count','named_eeg_channel_intersection','verified_same_standard_site_pairs','japanese_bad_channels_as_declared','all_ds007591_electrode_tsv_unique_git_blobs']},ensure_ascii=False))
