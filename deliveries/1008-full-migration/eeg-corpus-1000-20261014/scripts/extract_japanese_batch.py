#!/usr/bin/env python3
"""Extract exact selected Japanese trial windows from authentic public EDF ranges.

Self contained EDF parser and TAL decoder copied from the prior validated
extractor; no import from prior deliveries. Selection is fixed by cases.json.
Four PROCESS workers avoid using signal alarms in threads. The original
metadata, source header/range bytes, and calibration evidence are retained.
"""
from __future__ import annotations
import argparse
import concurrent.futures
import csv
import hashlib
import io
import json
import math
import os
import re
import signal
import sys
import time
import urllib.parse
import urllib.request
import urllib.error
from datetime import datetime, timezone
from pathlib import Path
import numpy as np

FS = 1200
POINTS = 3600
CSV_LABELS = ('EEG001', 'EEG064', 'EEG128')
ALL_LABELS = tuple(f'EEG{i:03d}' for i in range(1, 129))


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + '.partial')
    tmp.write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    tmp.replace(path)


class Deferred(RuntimeError):
    """A bounded invocation has no remaining network time."""


class HardRequestDeadline:
    """Bound the entire HTTP request on this Linux cloud, including redirects."""
    def __init__(self, seconds):
        self.seconds = seconds

    def __enter__(self):
        self.previous_handler = signal.getsignal(signal.SIGALRM)
        self.previous_timer = signal.getitimer(signal.ITIMER_REAL)
        if self.previous_timer[0]:
            raise RuntimeError('An existing process alarm must not be replaced')
        def expire(signum, frame):
            raise TimeoutError(f'Entire HTTP request exceeded {self.seconds:.3f} seconds')
        signal.signal(signal.SIGALRM, expire)
        signal.setitimer(signal.ITIMER_REAL, self.seconds)

    def __exit__(self, exc_type, exc, traceback):
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, self.previous_handler)


class Fetcher:
    def __init__(self, allow_download=False, timeout=15, network_budget=25):
        self.allow_download = allow_download
        self.timeout = min(15.0, float(timeout))
        self.network_budget = max(0.0, float(network_budget))
        self.network_used = 0.0
        self.requests_started = 0
        self.requests_completed = 0

    def get(self, url, path, byte_range=None, max_bytes=2_000_000):
        """Return saved real bytes with their actual HTTP evidence.

        An ignored Range, incorrect Content-Range or truncated payload fails.
        No success record or cache file is written for an unsuccessful request.
        """
        evidence_path = path.with_suffix(path.suffix + '.response.json')
        requested = f'bytes={byte_range[0]}-{byte_range[1]}' if byte_range else None
        if path.exists() and evidence_path.exists():
            body = path.read_bytes()
            evidence = json.loads(evidence_path.read_text(encoding='utf-8'))
            if evidence.get('source_url') != url or evidence.get('range_requested') != requested:
                raise ValueError(f'Cached source mismatch: {path}')
            if evidence.get('sha256') != sha256(body) or evidence.get('bytes_read') != len(body):
                raise ValueError(f'Cached byte/hash mismatch: {path}')
            self.validate(body, evidence, byte_range)
            return body, evidence
        if not self.allow_download:
            raise FileNotFoundError(f'No verified offline source cache: {path}; no network attempted')
        remaining = self.network_budget - self.network_used
        if remaining < 1:
            raise Deferred('Network budget exhausted; resume the same command to reuse verified caches')
        path.parent.mkdir(parents=True, exist_ok=True)
        headers = {'User-Agent': 'EEG-source-extraction/1.0', 'Accept-Encoding': 'identity'}
        if requested:
            headers['Range'] = requested
            max_bytes = byte_range[1] - byte_range[0] + 1
        request = urllib.request.Request(url, headers=headers)
        self.requests_started += 1
        start = time.monotonic()
        try:
            with HardRequestDeadline(min(self.timeout, remaining)), urllib.request.urlopen(
                    request, timeout=min(self.timeout, remaining)) as response:
                status = response.status
                if status != (206 if byte_range else 200):
                    raise ValueError(f'Unexpected HTTP status {status}, required {206 if byte_range else 200}')
                body = response.read(max_bytes + 1)
                if len(body) > max_bytes:
                    raise ValueError('Response exceeded bounded byte limit')
                evidence = {
                    'source_url': url,
                    'final_url_without_query': urllib.parse.urlunsplit(
                        urllib.parse.urlsplit(response.geturl())._replace(query='', fragment='')),
                    'status': status,
                    'range_requested': requested,
                    'content_range': response.headers.get('Content-Range'),
                    'content_length': response.headers.get('Content-Length'),
                    'content_encoding': response.headers.get('Content-Encoding'),
                    'etag': response.headers.get('ETag'),
                    'last_modified': response.headers.get('Last-Modified'),
                    'bytes_read': len(body),
                    'sha256': sha256(body),
                    'utc_checked': datetime.now(timezone.utc).isoformat(),
                    'TLS_verification': 'urllib default CA verification; inherited proxy/CA preserved',
                }
                self.validate(body, evidence, byte_range)
        finally:
            self.network_used += time.monotonic() - start
        tmp = path.with_suffix(path.suffix + '.partial')
        tmp.write_bytes(body)
        tmp.replace(path)
        write_json(evidence_path, evidence)
        self.requests_completed += 1
        return body, evidence

    @staticmethod
    def validate(body, evidence, byte_range):
        if evidence.get('content_encoding') not in (None, '', 'identity'):
            raise ValueError('Encoded response would invalidate EDF byte offsets')
        if byte_range:
            match = re.fullmatch(r'bytes (\d+)-(\d+)/(\d+)', evidence.get('content_range') or '')
            if evidence.get('status') != 206 or not match:
                raise ValueError('EDF Range needs actual HTTP 206 and exact Content-Range')
            first, last, total = map(int, match.groups())
            if (first, last) != tuple(byte_range) or len(body) != last - first + 1 or last >= total:
                raise ValueError('EDF Range position, length or total inconsistent')
        elif evidence.get('status') != 200:
            raise ValueError('Metadata response must be actual HTTP 200')
        if evidence.get('content_length') is not None and int(evidence['content_length']) != len(body):
            raise ValueError('Response Content-Length differs from actual bytes')


def parse_edf_header(header):
    """Parse grouped EDF signal header fields from their real fixed-width bytes."""
    if len(header) < 256 or header[:8].strip() != b'0':
        raise ValueError('Not a supported little-endian EDF header')
    def ascii_value(start, stop):
        return header[start:stop].decode('ascii').strip()
    header_bytes = int(ascii_value(184, 192))
    signals = int(ascii_value(252, 256))
    record_duration = float(ascii_value(244, 252))
    records = int(ascii_value(236, 244))
    reserved = ascii_value(192, 236)
    if signals <= 128 or header_bytes != 256 * (signals + 1) or len(header) < header_bytes:
        raise ValueError('EDF signal count or full header length invalid')
    if not math.isfinite(record_duration) or record_duration <= 0 or not reserved.startswith('EDF+C'):
        raise ValueError('Expected continuous EDF+C with positive record duration')
    widths = [('label', 16), ('transducer', 80), ('physical_unit', 8),
              ('physical_min', 8), ('physical_max', 8), ('digital_min', 8),
              ('digital_max', 8), ('prefilter', 80), ('samples_per_record', 8), ('reserved', 32)]
    channels = [dict(index=i) for i in range(signals)]
    cursor = 256
    for name, width in widths:
        for i in range(signals):
            value = header[cursor + i * width:cursor + (i + 1) * width].decode('ascii').strip()
            if name in ('physical_min', 'physical_max'):
                value = float(value)
            elif name in ('digital_min', 'digital_max', 'samples_per_record'):
                value = int(value)
            channels[i][name] = value
        cursor += signals * width
    if cursor != header_bytes:
        raise ValueError('Grouped EDF fields did not cover exact header length')
    offset = 0
    for channel in channels:
        if channel['samples_per_record'] <= 0:
            raise ValueError('EDF signal has no samples')
        channel['record_byte_offset'] = offset
        channel['record_bytes'] = 2 * channel['samples_per_record']
        offset += channel['record_bytes']
    if len({c['label'] for c in channels}) != signals:
        raise ValueError('Ambiguous duplicate EDF signal labels')
    by_label = {c['label']: c for c in channels}
    for label in ALL_LABELS:
        channel = by_label.get(label)
        if channel is None or channel['samples_per_record'] / record_duration != FS:
            raise ValueError(f'{label} missing or not native {FS} Hz')
        if channel['physical_unit'] not in ('uV', 'µV'):
            raise ValueError(f'{label} physical unit not explicitly microvolts')
        if channel['digital_min'] >= channel['digital_max']:
            raise ValueError(f'{label} digital calibration invalid')
        if not (math.isfinite(channel['physical_min']) and math.isfinite(channel['physical_max'])
                and channel['physical_min'] < channel['physical_max']):
            raise ValueError(f'{label} physical calibration invalid')
    annotations = [c for c in channels if c['label'] == 'EDF Annotations']
    if not annotations:
        raise ValueError('EDF+C continuity cannot be verified without annotation signal')
    return {'header_bytes': header_bytes, 'signals': signals, 'records': records,
            'record_duration_seconds': record_duration, 'record_bytes': offset,
            'reserved': reserved, 'channels': channels,
            'header_sha256': sha256(header[:header_bytes]),
            'sampling_frequency_hz': FS, 'annotation_indices': [c['index'] for c in annotations]}


def timekeeper_onset(annotation_bytes):
    """Require an EDF+ timekeeping TAL (empty annotation, not a stimulus label)."""
    for tal in annotation_bytes.split(b'\0'):
        if not tal:
            continue
        parts = tal.split(b'\x14')
        if len(parts) >= 3 and not any(parts[1:]):
            onset_text = parts[0].split(b'\x15', 1)[0]
            value = float(onset_text.decode('ascii'))
            if math.isfinite(value):
                return value
    raise ValueError('Record lacks a real EDF+ timekeeping TAL')


def decode_excerpt(raw, header, first_record, last_record, start_sample):
    record_bytes = header['record_bytes']
    if len(raw) != (last_record - first_record + 1) * record_bytes:
        raise ValueError('Raw excerpt does not contain complete requested EDF records')
    by_label = {c['label']: c for c in header['channels']}
    native_channels = [by_label[label] for label in ALL_LABELS]
    spr = native_channels[0]['samples_per_record']
    record_duration = header['record_duration_seconds']
    blocks, tal_times = [], []
    annotation = header['channels'][header['annotation_indices'][0]]
    for index in range(first_record, last_record + 1):
        record = raw[(index - first_record) * record_bytes:(index - first_record + 1) * record_bytes]
        a = annotation['record_byte_offset']
        actual_time = timekeeper_onset(record[a:a + annotation['record_bytes']])
        if abs(actual_time - index * record_duration) > 1e-6:
            raise ValueError(f'EDF+C time discontinuity at record {index}: {actual_time}')
        tal_times.append(actual_time)
        blocks.append(np.stack([np.frombuffer(record, dtype='<i2',
                          count=c['samples_per_record'], offset=c['record_byte_offset']).copy()
                          for c in native_channels]))
    full = np.concatenate(blocks, axis=1)
    offset = start_sample - first_record * spr
    values = full[:, offset:offset + POINTS]
    if values.shape != (128, POINTS):
        raise ValueError('Selected raw excerpt is not exactly 128 by 3600 native samples')
    if any(np.any(values[i] < c['digital_min']) or np.any(values[i] > c['digital_max'])
           for i, c in enumerate(native_channels)):
        raise ValueError('Raw int16 values exceed source digital calibration bounds')
    pmin = np.array([c['physical_min'] for c in native_channels])[:, None]
    pmax = np.array([c['physical_max'] for c in native_channels])[:, None]
    dmin = np.array([c['digital_min'] for c in native_channels])[:, None]
    dmax = np.array([c['digital_max'] for c in native_channels])[:, None]
    gain = (pmax - pmin) / (dmax - dmin)
    physical = (values.astype(np.float64) - dmin) * gain + pmin
    if not np.isfinite(physical).all():
        raise ValueError('Non-finite calibrated EEG values')
    return values, physical, gain[:, 0], tal_times


def read_tsv(body):
    return list(csv.DictReader(io.StringIO(body.decode('utf-8-sig')), delimiter='\t'))


class RetryFetcher(Fetcher):
    """A request has 15 seconds total, with at most two retry attempts."""
    def __init__(self, allow_download):
        super().__init__(allow_download=allow_download, timeout=15, network_budget=1e9)

    def get(self, *args, **kwargs):
        for attempt in range(3):
            try:
                return super().get(*args, **kwargs)
            except (urllib.error.URLError, TimeoutError, ConnectionError, OSError):
                if not self.allow_download or attempt == 2:
                    raise
                time.sleep(0.2 * (attempt + 1))
        raise RuntimeError('unreachable')


def git_blob_sha(body):
    return hashlib.sha1(b'blob ' + str(len(body)).encode() + b'\0' + body).hexdigest()


def check_recording_metadata(root, record):
    """Verify saved public source files against pinned Git object evidence."""
    bodies = {}
    for suffix in ('_events.tsv', '_eeg.json', '_channels.tsv'):
        source = record['sources'][suffix]
        path = root / source['metadata_path']
        body = path.read_bytes()
        if git_blob_sha(body) != source['git_blob_sha1']:
            raise ValueError(f'Pinned source blob changed: {path}')
        bodies[suffix] = body
    metadata = json.loads(bodies['_eeg.json'])
    if metadata.get('SamplingFrequency') != FS or metadata.get('EEGReference') != 'FCz':
        raise ValueError('Metadata must confirm native 1200 Hz and reference FCz')
    if metadata.get('ManufacturersModelName') != 'g.Pangolin' or metadata.get('TaskName') != 'Auditory Listening and Covert Speech':
        raise ValueError('Metadata task/device does not match fixed cohort')
    channel_rows = {r['name']: r for r in read_tsv(bodies['_channels.tsv'])}
    for label in ALL_LABELS:
        row = channel_rows.get(label)
        if not row or row['type'] != 'EEG' or row['units'] not in ('µV', 'uV', 'μV'):
            raise ValueError(f'Authoritative channels.tsv must confirm {label} EEG µV')
    return bodies, metadata


def reuse_prior_header(path, trial):
    """Copy an existing verified source header; prior outputs remain untouched."""
    if path.exists():
        return
    legacy = (Path('/workspace/eeg-expansion-20261014-v2/japanese/source-records') /
              f"{trial['session']}_{trial['run']}" / 'header.range.bin')
    legacy_response = legacy.with_suffix(legacy.suffix + '.response.json')
    if not legacy.exists() or not legacy_response.exists():
        return
    body = legacy.read_bytes()
    evidence = json.loads(legacy_response.read_text())
    if evidence.get('source_url') != trial['edf_url'] or evidence.get('range_requested') != 'bytes=0-65535':
        return
    if sha256(body) != evidence.get('sha256') or len(body) != evidence.get('bytes_read'):
        return
    Fetcher.validate(body, evidence, (0, 65535))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(body)
    evidence['reused_from_prior_verified_header'] = str(legacy)
    write_json(path.with_suffix(path.suffix + '.response.json'), evidence)


def verify_saved_manifest(destination, case):
    path = destination / 'japanese-extraction.json'
    if not path.exists():
        return None
    manifest = json.loads(path.read_text())
    if (manifest.get('case_id') != case['case_id'] or manifest.get('word') != case['word'] or
            manifest.get('trial_id') != case['japanese']['trial_id'] or
            manifest.get('exact_task_onset_sample') != case['japanese']['sample'] or
            manifest.get('status') != 'extracted_actual_source_bytes'):
        raise ValueError('Saved successful manifest differs from fixed case selection')
    for filename, evidence in manifest['files'].items():
        file = destination / filename
        body = file.read_bytes()
        if len(body) != evidence['bytes'] or sha256(body) != evidence['sha256']:
            raise ValueError(f'Saved case artifact hash mismatch: {file}')
    return manifest


def extract_case(case, root, record, bodies, metadata, header, header_http, header_path, fetcher):
    jp = case['japanese']
    case_id, word = case['case_id'], case['word']
    if not re.fullmatch(r'EEGPAIR-\d{4,6}', case_id):
        raise ValueError('Unsafe or unexpected case ID')
    if jp['recording_id'] != record['recording_id'] or jp['edf_url'] != record['edf_url']:
        raise ValueError('Case recording or EDF URL does not match recording catalog')
    if jp.get('condition') != 'covert' or jp.get('task') != 'listeningcovert' or jp.get('duration_seconds') != 5.0:
        raise ValueError('Selected case is not a cataloged five-second covert trial')
    destination = root / 'eeg' / 'japanese' / case_id
    destination.mkdir(parents=True, exist_ok=True)
    prior = verify_saved_manifest(destination, case)
    if prior:
        return {'case_id': case_id, 'word': word, 'trial_id': jp['trial_id'],
                'status': 'complete', 'reused_verified_artifacts': True,
                'manifest': str((destination / 'japanese-extraction.json').relative_to(root)),
                'points': POINTS}
    sample = int(jp['sample'])
    lines = bodies['_events.tsv'].decode('utf-8').splitlines()
    line_number = int(jp['source_event_line_number'])
    if lines[line_number - 1] != jp['source_event_raw']:
        raise ValueError('Exact original event line differs from fixed candidate metadata')
    fields = lines[0].split('\t')
    event = dict(zip(fields, lines[line_number - 1].split('\t')))
    rows = read_tsv(bodies['_events.tsv'])
    selected = [r for r in rows if r['trial_type'] == 'covert' and int(r['sample']) == sample]
    if len(selected) != 1 or selected[0] != event or event['value'] != jp['text']:
        raise ValueError('Original covert event is not unique at selected exact sample/label')
    if float(event['duration']) != 5 or word not in event['value'] or abs(float(event['onset']) * FS - sample) > 0.1:
        raise ValueError('Original task duration, ASR word, or sample position invalid')
    spr = header['channels'][0]['samples_per_record']
    first = sample // spr
    last = (sample + POINTS - 1) // spr
    if header['records'] >= 0 and last >= header['records']:
        raise ValueError('Selected excerpt exceeds actual EDF record count')
    byte_first = header['header_bytes'] + first * header['record_bytes']
    byte_last = header['header_bytes'] + (last + 1) * header['record_bytes'] - 1
    raw, range_http = fetcher.get(jp['edf_url'], destination / 'source-record-range.bin', (byte_first, byte_last))
    if int(range_http['content_range'].split('/')[-1]) != record['edf_size_bytes']:
        raise ValueError('Excerpt content-range total differs from pinned EDF annex size')
    original, calibrated, gains, tal_times = decode_excerpt(raw, header, first, last, sample)
    relative = np.arange(POINTS, dtype=np.float64) / FS
    npz_path = destination / 'japanese-all128-int16.npz'
    by_label = {c['label']: c for c in header['channels']}
    np.savez_compressed(npz_path, raw_int16=original,
                        time_relative_s=relative,
                        absolute_sample_indices=np.arange(sample, sample + POINTS),
                        channel_labels=np.array(ALL_LABELS), gain_uV_per_count=gains,
                        physical_min=np.array([by_label[label]['physical_min'] for label in ALL_LABELS]),
                        physical_max=np.array([by_label[label]['physical_max'] for label in ALL_LABELS]),
                        digital_min=np.array([by_label[label]['digital_min'] for label in ALL_LABELS]),
                        digital_max=np.array([by_label[label]['digital_max'] for label in ALL_LABELS]),
                        header_sha256=np.array(header['header_sha256']))
    csv_path = destination / 'japanese-raw.csv'
    csv_indices = [ALL_LABELS.index(label) for label in CSV_LABELS]
    with csv_path.open('w', encoding='utf-8', newline='') as stream:
        writer = csv.writer(stream)
        writer.writerow(['time_s'] + [label + '_uV' for label in CSV_LABELS])
        for i in range(POINTS):
            writer.writerow([f'{relative[i]:.12f}'] + [f'{calibrated[j, i]:.12f}' for j in csv_indices])
    reloaded = np.loadtxt(csv_path, delimiter=',', skiprows=1)
    error = float(np.max(np.abs(reloaded[:, 1:].T - calibrated[csv_indices])))
    if reloaded.shape != (POINTS, 4) or error > 5.1e-10 or np.max(np.abs(reloaded[:, 0] - relative)) > 5.1e-13:
        raise ValueError('CSV native time/numeric serialization check failed')
    with np.load(npz_path) as npz:
        if npz['raw_int16'].dtype != np.dtype('int16') or not np.array_equal(npz['raw_int16'], original):
            raise ValueError('Saved 128-channel integer NPZ changed original samples')
    manifest = {
        'status': 'extracted_actual_source_bytes', 'case_id': case_id, 'word': word,
        'trial_id': jp['trial_id'], 'recording_id': jp['recording_id'],
        'event_original_row': event, 'event_original_line': lines[line_number - 1],
        'source_event_line_number': line_number,
        'ASR_label_provenance': 'Author-provided ASR transcript; no human listening/spelling validation claimed',
        'source_url': jp['edf_url'], 'source_metadata_git_commit': jp['pinned_git_commit'],
        'exact_task_onset_sample': sample, 'exact_task_onset_seconds': sample / FS,
        'event_onset_rounding_error_seconds': float(event['onset']) - sample / FS,
        'native_sampling_hz': FS, 'native_points': POINTS, 'window_seconds_half_open': [0, 3],
        'native_channel_labels': list(ALL_LABELS), 'CSV_channels': list(CSV_LABELS),
        'fixed_display_channel': 'EEG001', 'reference_metadata': metadata['EEGReference'],
        'raw_integer_dtype': 'signed little-endian int16', 'physical_unit': 'microvolts',
        'calibration_formula': '(digital-digital_min)*(physical_max-physical_min)/(digital_max-digital_min)+physical_min',
        'gains_uV_per_count': {label: float(gains[ALL_LABELS.index(label)]) for label in CSV_LABELS},
        'no_added_filter_baseline_normalization_rereference_resampling_or_average': True,
        'EDF_C_record_timekeepers_seconds': tal_times, 'first_record': first, 'last_record': last,
        'source_range_start_byte': byte_first, 'source_range_end_byte': byte_last,
        'source_http': {'header': header_http, 'excerpt': range_http},
        'source_recording_metadata': record['sources'],
        'header_source_file': str(header_path.relative_to(root)),
        'header_parsed_file': str(header_path.with_name('header.parsed.json').relative_to(root)),
        'header_sha256': header['header_sha256'],
        'edf_expected_whole_file_size_bytes': record['edf_size_bytes'],
        'edf_expected_whole_file_sha256_from_annex_pointer': record['edf_sha256_expected'],
        'csv_max_serialization_rounding_error_uV': error,
        'csv_physical_value_decimal_places': 12,
        'descriptive_QC_fixed_selected_channels': {
            label: {'minimum_uV': float(calibrated[index].min()), 'maximum_uV': float(calibrated[index].max()),
                    'peak_to_peak_uV': float(np.ptp(calibrated[index])),
                    'digital_unique_values': int(len(np.unique(original[index]))),
                    'saturated_samples': int(np.count_nonzero((original[index] == by_label[label]['digital_min']) |
                                                              (original[index] == by_label[label]['digital_max'])))}
            for label, index in zip(CSV_LABELS, csv_indices)},
        'files': {p.name: {'bytes': p.stat().st_size, 'sha256': sha256(p.read_bytes())}
                  for p in (csv_path, npz_path, destination / 'source-record-range.bin')},
        'whole_edf_downloaded_or_full_file_hashed': False,
        'word_specific_onset_known': False, 'electrode_anatomical_match_to_Chinese_Cz_claimed': False,
        'controlled_same_word_or_language_effect_claimed': False,
        'psychological_inner_speech_onset_independently_measured': False,
        'selection_is_predeclared_metadata_only': True,
    }
    write_json(destination / 'japanese-extraction.json', manifest)
    return {'case_id': case_id, 'word': word, 'trial_id': jp['trial_id'], 'status': 'complete',
            'reused_verified_artifacts': False,
            'manifest': str((destination / 'japanese-extraction.json').relative_to(root)),
            'points': POINTS}


def worker_recording(job):
    root, cases, record, download = job
    root = Path(root)
    successes, failures = [], []
    fetcher = RetryFetcher(download)
    try:
        bodies, metadata = check_recording_metadata(root, record)
        header_path = root / 'eeg' / 'japanese' / 'source-recordings' / record['recording_id'] / 'header.range.bin'
        reuse_prior_header(header_path, cases[0]['japanese'])
        header_body, header_http = fetcher.get(record['edf_url'], header_path, (0, 65535))
        if int(header_http['content_range'].split('/')[-1]) != record['edf_size_bytes']:
            raise ValueError('EDF header Content-Range size differs from pinned annex pointer size')
        header = parse_edf_header(header_body)
        if header['records'] >= 0 and header['header_bytes'] + header['records'] * header['record_bytes'] != record['edf_size_bytes']:
            raise ValueError('Parsed EDF dimensions do not cover exact expected whole-file size')
        write_json(header_path.with_name('header.parsed.json'), header)
    except Exception as error:
        return {'recording_id': record['recording_id'], 'completed': [],
                'failures': [{'case_id': c['case_id'], 'word': c['word'], 'stage': 'source_metadata_or_header',
                              'error_type': type(error).__name__, 'message': str(error)} for c in cases]}
    for case in cases:
        try:
            successes.append(extract_case(case, root, record, bodies, metadata, header, header_http, header_path, fetcher))
        except Exception as error:
            failures.append({'case_id': case['case_id'], 'word': case['word'], 'stage': 'exact_trial_extraction',
                             'error_type': type(error).__name__, 'message': str(error)})
    return {'recording_id': record['recording_id'], 'completed': successes, 'failures': failures,
            'requests_started': fetcher.requests_started, 'requests_completed': fetcher.requests_completed,
            'request_seconds': fetcher.network_used}


def repair_csv_precision(root, cases):
    """Rewrite saved physical CSV from retained original counts, without network."""
    completed, skipped, errors = [], [], []
    for case in cases:
        destination = root / 'eeg' / 'japanese' / case['case_id']
        if not (destination / 'japanese-extraction.json').exists():
            skipped.append(case['case_id'])
            continue
        try:
            manifest = verify_saved_manifest(destination, case)
            header_body = (root / manifest['header_source_file']).read_bytes()
            header = parse_edf_header(header_body)
            if header['header_sha256'] != manifest['header_sha256']:
                raise ValueError('Saved original header differs from successful extraction evidence')
            by_label = {c['label']: c for c in header['channels']}
            with np.load(destination / 'japanese-all128-int16.npz') as npz:
                original = npz['raw_int16']
                relative = npz['time_relative_s']
                if original.dtype != np.dtype('int16') or original.shape != (128, POINTS):
                    raise ValueError('Saved original integer NPZ dimensions invalid')
            indices = [ALL_LABELS.index(label) for label in CSV_LABELS]
            physical = np.stack([(original[index].astype(np.float64) - by_label[label]['digital_min']) *
                                 ((by_label[label]['physical_max'] - by_label[label]['physical_min']) /
                                  (by_label[label]['digital_max'] - by_label[label]['digital_min'])) +
                                 by_label[label]['physical_min'] for label, index in zip(CSV_LABELS, indices)])
            csv_path = destination / 'japanese-raw.csv'
            temporary = destination / 'japanese-raw.csv.precision-repair'
            with temporary.open('w', encoding='utf-8', newline='') as stream:
                writer = csv.writer(stream)
                writer.writerow(['time_s'] + [label + '_uV' for label in CSV_LABELS])
                for i in range(POINTS):
                    writer.writerow([f'{relative[i]:.12f}'] + [f'{physical[j, i]:.12f}' for j in range(3)])
            reloaded = np.loadtxt(temporary, delimiter=',', skiprows=1)
            error = float(np.max(np.abs(reloaded[:, 1:].T - physical)))
            if error > 5.1e-10 or np.max(np.abs(reloaded[:, 0] - relative)) > 5.1e-13:
                raise ValueError('Twelve-decimal CSV serialization failed required numeric accuracy')
            temporary.replace(csv_path)
            manifest['csv_max_serialization_rounding_error_uV'] = error
            manifest['csv_physical_value_decimal_places'] = 12
            manifest['csv_precision_repair_preserved_source_bytes_and_original_counts'] = True
            manifest['files'][csv_path.name] = {'bytes': csv_path.stat().st_size, 'sha256': sha256(csv_path.read_bytes())}
            write_json(destination / 'japanese-extraction.json', manifest)
            completed.append({'case_id': case['case_id'], 'csv_serialization_error_uV': error})
        except Exception as error:
            errors.append({'case_id': case['case_id'], 'message': str(error), 'error_type': type(error).__name__})
    status = {'utc_created': datetime.now(timezone.utc).isoformat(), 'completed_count': len(completed),
              'skipped_without_extraction_count': len(skipped), 'errors': errors,
              'csv_physical_value_decimal_places': 12, 'completed': completed, 'skipped': skipped,
              'network_requests': 0, 'source_bytes_and_original_integer_counts_unchanged': True}
    write_json(root / 'eeg' / 'japanese' / 'csv-serialization-repair.json', status)
    print(json.dumps({k:status[k] for k in ['completed_count', 'skipped_without_extraction_count', 'errors']}), flush=True)
    return 0 if not errors else 2


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument('--cases', type=Path)
    parser.add_argument('--download', action='store_true')
    parser.add_argument('--workers', type=int, default=4)
    parser.add_argument('--only', nargs='*')
    parser.add_argument('--repair-csv', action='store_true', help='Offline rewrite successful CSVs at twelve decimal places')
    args = parser.parse_args()
    if args.workers < 1 or args.workers > 4:
        parser.error('Use one to four process workers')
    root = args.root.resolve()
    cases_path = args.cases or root / 'catalog' / 'pairing' / 'cases.json'
    all_cases = json.loads(cases_path.read_text())
    cases = [c for c in all_cases if not args.only or c['case_id'] in args.only]
    if args.only and len(cases) != len(set(args.only)):
        parser.error('Unknown or duplicate case ID')
    if len({c['japanese']['trial_id'] for c in cases}) != len(cases):
        raise ValueError('Fixed case selection reuses a Japanese trial for more than one word')
    if len({c['word'] for c in cases}) != len(cases):
        raise ValueError('Fixed case selection repeats a shared word')
    if args.repair_csv:
        return repair_csv_precision(root, cases)
    summary = json.loads((root / 'catalog' / 'japanese-summary.json').read_text())
    record_map = {r['recording_id']: r for r in summary['recordings']}
    groups = {}
    for case in cases:
        groups.setdefault(case['japanese']['recording_id'], []).append(case)
    ordered = sorted(groups, key=lambda k: (-len(groups[k]), k))
    jobs = [(str(root), groups[key], record_map[key], args.download) for key in ordered]
    completed, failures, finished_recordings = [], [], []
    requests_started, requests_completed, request_seconds = 0, 0, 0.0
    started = datetime.now(timezone.utc).isoformat()
    status_path = root / 'eeg' / 'japanese-extraction-status.json'
    def save_status(final=False):
        status = {
            'started_at_utc': started, 'updated_at_utc': datetime.now(timezone.utc).isoformat(),
            'status': ('complete' if len(completed) == len(cases) else 'incomplete') if final else 'running',
            'cases_source': str(cases_path.relative_to(root)), 'cases_sha256': sha256(cases_path.read_bytes()),
            'candidate_count': len(cases), 'distinct_shared_words': len({c['word'] for c in cases}),
            'selected_unique_japanese_trials': len({c['japanese']['trial_id'] for c in cases}),
            'completed_count': len(completed), 'failed_count': len(failures),
            'recordings_count': len(groups), 'finished_recordings_count': len(finished_recordings),
            'native_points_per_case': POINTS, 'sampling_frequency_hz': FS,
            'process_workers': args.workers, 'http_timeout_seconds': 15, 'maximum_retries_per_request': 2,
            'HTTP_requests_started': requests_started, 'HTTP_requests_completed': requests_completed,
            'HTTP_request_seconds_summed': request_seconds,
            'completed': sorted(completed, key=lambda x: x['case_id']),
            'failures': sorted(failures, key=lambda x: x['case_id']),
            'finished_recordings': sorted(finished_recordings),
            'selection_is_predeclared_metadata_only': True,
            'whole_EDF_downloaded_or_hashed': False,
        }
        write_json(status_path, status)
        return status
    save_status()
    with concurrent.futures.ProcessPoolExecutor(max_workers=args.workers) as pool:
        futures = [pool.submit(worker_recording, job) for job in jobs]
        for future in concurrent.futures.as_completed(futures):
            result = future.result()
            completed.extend(result['completed'])
            failures.extend(result['failures'])
            finished_recordings.append(result['recording_id'])
            requests_started += result.get('requests_started', 0)
            requests_completed += result.get('requests_completed', 0)
            request_seconds += result.get('request_seconds', 0)
            status = save_status()
            print(json.dumps({k: status[k] for k in ['candidate_count', 'completed_count', 'failed_count',
                                                   'recordings_count', 'finished_recordings_count']}), flush=True)
    status = save_status(final=True)
    print(json.dumps({'status': status['status'], 'completed': len(completed), 'failed': len(failures)}), flush=True)
    return 0 if status['status'] == 'complete' else 2


if __name__ == '__main__':
    sys.exit(main())

