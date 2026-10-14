#!/usr/bin/env python3
"""Catalog authentic covert trials using only public BIDS task/text metadata.

No waveform samples are downloaded or consulted by this script. EDF files in
the Git tree are annex pointer blobs, not EEG matrices. All source metadata are
verified against the pinned public Git blob IDs.
"""
from __future__ import annotations

import argparse
import concurrent.futures
import csv
import datetime as dt
import hashlib
import io
import json
import re
import time
import urllib.error
import urllib.request
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / 'catalog' / 'japanese-sources'
OLD = Path('/workspace/eeg-expansion-20261014-v2/japanese/source-records')
COMMIT = '2e4306dfa3e742ad5201c993e041af86a6468130'
GITHUB_RAW = f'https://raw.githubusercontent.com/nemarDatasets/on007808/{COMMIT}/'
PUBLIC_BASE = 'https://data.nemar.org/on007808/v1.0.0/'
SELECTED_CHANNELS = ['EEG001', 'EEG064', 'EEG128']


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + '.tmp')
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n')
    temporary.replace(path)


def git_blob_sha(body):
    return hashlib.sha1(b'blob ' + str(len(body)).encode() + b'\0' + body).hexdigest()


def fetch(path, destination, git_sha, *, pointer=False, legacy=None):
    """Bounded HTTP fetch; inherited proxy and trusted CA settings stay intact."""
    if destination.exists():
        body = destination.read_bytes()
        if git_blob_sha(body) == git_sha:
            return body
    if legacy and legacy.exists():
        body = legacy.read_bytes()
        if git_blob_sha(body) == git_sha:
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_bytes(body)
            old_response = legacy.with_name(legacy.name + '.response.json')
            response = json.loads(old_response.read_text()) if old_response.exists() else {}
            response.update({'reused_from': str(legacy), 'git_blob_sha1': git_sha,
                             'pinned_git_commit': COMMIT, 'git_blob_verified': True})
            write_json(destination.with_name(destination.name + '.response.json'), response)
            return body
    url = (GITHUB_RAW if pointer else PUBLIC_BASE) + path
    for attempt in range(3):
        try:
            request = urllib.request.Request(url, headers={'User-Agent': 'EEG-corpus-source-catalog/1.0'})
            with urllib.request.urlopen(request, timeout=15) as response:
                body = response.read()
                if git_blob_sha(body) != git_sha:
                    raise ValueError(f'Source Git blob mismatch: {path}')
                metadata = {
                    'source_url': url, 'final_url_without_query': response.url.split('?')[0],
                    'status': response.status, 'content_length': response.headers.get('Content-Length'),
                    'etag': response.headers.get('ETag'),
                    'last_modified': response.headers.get('Last-Modified'), 'bytes_read': len(body),
                    'sha256': hashlib.sha256(body).hexdigest(), 'git_blob_sha1': git_sha,
                    'pinned_git_commit': COMMIT, 'git_blob_verified': True,
                    'utc_checked': dt.datetime.now(dt.timezone.utc).isoformat(),
                    'TLS_verification': 'urllib default CA verification; inherited proxy/CA preserved',
                    'source_is_annex_pointer': pointer,
                }
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_bytes(body)
            write_json(destination.with_name(destination.name + '.response.json'), metadata)
            return body
        except (urllib.error.URLError, TimeoutError, ConnectionError, OSError):
            if attempt == 2:
                raise
            time.sleep(0.2 * (attempt + 1))
    raise RuntimeError(path)


def catalog_recording(events_path, entries):
    stem = events_path.removesuffix('_events.tsv')
    rid = Path(stem).name
    subject, session = events_path.split('/')[:2]
    run = re.search(r'_run-([^_]+)', rid).group(1)
    local = SOURCE / rid
    old = OLD / f'{session}_run-{run}'
    loaded = {}
    destinations = {'_events.tsv': 'events.tsv', '_eeg.json': 'eeg.json',
                    '_channels.tsv': 'channels.tsv', '_eeg.edf': 'edf.annex-pointer.txt'}
    for suffix, filename in destinations.items():
        source_path = stem + suffix
        loaded[suffix] = fetch(source_path, local / filename, entries[source_path]['sha'],
                               pointer=suffix == '_eeg.edf',
                               legacy=(old / filename) if suffix != '_eeg.edf' else None)
    eeg = json.loads(loaded['_eeg.json'])
    fs = float(eeg['SamplingFrequency'])
    if fs != 1200 or eeg['ManufacturersModelName'] != 'g.Pangolin':
        raise ValueError(f'Acquisition does not match fixed catalog protocol: {rid}')
    channels = list(csv.DictReader(io.StringIO(loaded['_channels.tsv'].decode('utf-8')), delimiter='\t'))
    eeg_channels = [r for r in channels if r['type'] == 'EEG']
    channel_map = {r['name']: r for r in channels}
    if len(eeg_channels) != 128:
        raise ValueError(f'Expected 128 Pangolin EEG channels: {rid}')
    for name in SELECTED_CHANNELS:
        c = channel_map[name]
        if c['type'] != 'EEG' or c['units'] not in ('µV', 'uV', 'μV'):
            raise ValueError(f'Channel/unit mismatch in {rid}: {name}')
    pointer = loaded['_eeg.edf'].decode().strip()
    annex_match = re.search(r'(SHA256E-s(\d+)--([a-f0-9]{64})\.edf)', pointer)
    if not annex_match:
        raise ValueError(f'Unexpected EDF annex pointer: {rid}')
    raw_lines = loaded['_events.tsv'].decode('utf-8').splitlines()
    fields = raw_lines[0].split('\t')
    trials, missing_asr, seen_samples, duplicates = [], 0, set(), []
    task_counts = Counter()
    for line_number, raw in enumerate(raw_lines[1:], start=2):
        row = dict(zip(fields, raw.split('\t')))
        task_counts[row['trial_type']] += 1
        if row['trial_type'] != 'covert':
            continue
        sample = int(row['sample'])
        if sample in seen_samples:
            duplicates.append({'line_number': line_number, 'sample': sample})
            continue
        seen_samples.add(sample)
        label = row['value']
        if label.strip().lower() in ('n/a', '', 'na'):
            missing_asr += 1
            continue
        onset, duration = float(row['onset']), float(row['duration'])
        if duration != 5.0:
            raise ValueError(f'Unexpected covert duration: {rid}:{line_number}')
        if abs(onset * fs - sample) > 0.1:
            raise ValueError(f'ASR event sample/onset inconsistent: {rid}:{line_number}')
        trial_id = rid + f'__sample-{sample}'
        trials.append({
            'id': trial_id, 'trial_id': trial_id, 'unique_trial_key': trial_id,
            'recording_id': rid, 'subject': subject, 'participant_id': subject,
            'session': session, 'run': 'run-' + run, 'acq': 'pangolin',
            'task': 'listeningcovert', 'condition': 'covert', 'trial_type': 'covert',
            'sample': sample, 'onset': onset, 'onset_seconds': onset,
            'duration_seconds': duration, 'n_samples': int(duration * fs),
            'text': label, 'asr_label': label, 'label_is_asr': True,
            'asr_label_verified_by_listening': False,
            'fs_hz': int(fs), 'sample_rate': int(fs),
            'channel_names': SELECTED_CHANNELS, 'channel_units': 'µV',
            'source_file': events_path, 'source_events_path': events_path,
            'source_events_url': PUBLIC_BASE + events_path,
            'trial_index': line_number - 2, 'source_event_line_number': line_number,
            'source_event_raw': raw, 'source_event_row': row,
            'eeg_file': PUBLIC_BASE + stem + '_eeg.edf',
            'edf_url': PUBLIC_BASE + stem + '_eeg.edf',
            'recording_source_directory': str(local.relative_to(ROOT)),
            'dataset_version': '1.0.0', 'pinned_git_commit': COMMIT,
        })
    return trials, {
        'recording_id': rid, 'subject': subject, 'session': session, 'run': 'run-' + run,
        'acq': 'pangolin', 'task': 'listeningcovert', 'SamplingFrequency': int(fs),
        'EEGReference': eeg.get('EEGReference'), 'EEGPlacementScheme': eeg.get('EEGPlacementScheme'),
        'EEGChannelCount': len(eeg_channels), 'eeg_channel_names': [r['name'] for r in eeg_channels],
        'eeg_channel_units': sorted({r['units'] for r in eeg_channels}),
        'event_type_counts': dict(task_counts), 'eligible_text_trials': len(trials),
        'missing_asr_count': missing_asr, 'duplicate_sample_events': duplicates,
        'sources': {suffix: {'bids_path': stem + suffix, 'git_blob_sha1': entries[stem + suffix]['sha'],
                            'metadata_path': str((local / filename).relative_to(ROOT))}
                    for suffix, filename in destinations.items()},
        'edf_url': PUBLIC_BASE + stem + '_eeg.edf', 'edf_annex_key': annex_match.group(1),
        'edf_size_bytes': int(annex_match.group(2)), 'edf_sha256_expected': annex_match.group(3),
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--limit-runs', type=int, default=199)
    parser.add_argument('--workers', type=int, default=8)
    args = parser.parse_args()
    SOURCE.mkdir(parents=True, exist_ok=True)
    tree = json.loads((SOURCE / 'tree-main.json').read_text())
    if tree['sha'] != COMMIT or tree.get('truncated'):
        raise ValueError('Unexpected or truncated source Git tree')
    entries = {e['path']: e for e in tree['tree']}
    for filename in ('README.md', 'dataset_description.json', 'task-listeningcovert_acq-pangolin_events.json'):
        fetch(filename, SOURCE / filename, entries[filename]['sha'])
    event_paths = sorted(p for p in entries if p.startswith('sub-01/') and
                         '_task-listeningcovert_acq-pangolin_' in p and p.endswith('_events.tsv'))
    selected = event_paths[:args.limit_runs]
    by_recording, errors = {}, []
    with concurrent.futures.ThreadPoolExecutor(max_workers=args.workers) as pool:
        future_paths = {pool.submit(catalog_recording, p, entries): p for p in selected}
        for count, future in enumerate(concurrent.futures.as_completed(future_paths), start=1):
            p = future_paths[future]
            try:
                trials, recording = future.result()
                by_recording[recording['recording_id']] = (trials, recording)
            except Exception as exc:
                errors.append({'events_path': p, 'error': f'{type(exc).__name__}: {exc}'})
            if count % 10 == 0 or count == len(selected):
                print(json.dumps({'completed_runs': count, 'requested_runs': len(selected),
                                  'eligible_trials': sum(len(v[0]) for v in by_recording.values()),
                                  'errors': len(errors)}), flush=True)
    recordings = [by_recording[k][1] for k in sorted(by_recording)]
    all_trials = [t for k in sorted(by_recording) for t in sorted(by_recording[k][0], key=lambda t: t['sample'])]
    if len({t['trial_id'] for t in all_trials}) != len(all_trials):
        raise ValueError('Duplicate recording/sample trial IDs')
    write_json(ROOT / 'catalog' / 'japanese-trials.json', all_trials)
    inventory = Counter()
    for path in entries:
        if path.endswith('_events.tsv'):
            inventory[(path.split('/')[0], path.split('_task-')[1].split('_')[0],
                       path.split('_acq-')[1].split('_')[0])] += 1
    summary = {
        'dataset': 'EEG-Speech Brain Decoding Dataset', 'dataset_doi': '10.82901/nemar.on007808',
        'openneuro_doi': '10.18112/openneuro.ds007808.v1.0.0', 'dataset_version': '1.0.0',
        'license': 'CC0', 'pinned_git_commit': COMMIT, 'git_default_branch_current_commit_confirmed': COMMIT,
        'utc_catalog_created': dt.datetime.now(dt.timezone.utc).isoformat(),
        'network_policy': 'http unrestricted; inherited HTTP proxy and trusted CA configuration retained',
        'eligible_runs_available_in_tree': len(event_paths), 'requested_runs': len(selected),
        'cataloged_runs': len(recordings), 'cataloged_unique_covert_trials_with_asr': len(all_trials),
        'subject_count': len({t['subject'] for t in all_trials}),
        'session_count': len({t['session'] for t in all_trials}),
        'fixed_sampling_frequency_hz': 1200, 'fixed_acquisition': 'g.Pangolin',
        'fixed_display_channel': 'EEG001', 'CSV_channel_names': SELECTED_CHANNELS,
        'duration_seconds': 5.0, 'duplicate_definition': 'same recording_id and onset sample',
        'selection_policy': 'Public task, duration, acquisition, and ASR text metadata only. No EEG waveform was read.',
        'ASR_caveat': 'All text is public ASR transcript metadata. No listening correction or manual transcript validation has been performed.',
        'catalog_only_caveat': 'Metadata inventory confirms candidate trials; matrix extraction and waveform quality checks are separate work.',
        'catalog_trials_sha256': hashlib.sha256((ROOT / 'catalog' / 'japanese-trials.json').read_bytes()).hexdigest(),
        'entire_dataset_event_run_inventory': [{'subject': k[0], 'task': k[1], 'acq': k[2], 'runs': v}
                                               for k, v in sorted(inventory.items())],
        'recordings': recordings, 'errors': errors,
    }
    write_json(ROOT / 'catalog' / 'japanese-summary.json', summary)
    print(json.dumps({k: summary[k] for k in ['cataloged_runs', 'cataloged_unique_covert_trials_with_asr',
                                             'subject_count', 'session_count', 'errors']}, ensure_ascii=False), flush=True)


if __name__ == '__main__':
    main()
