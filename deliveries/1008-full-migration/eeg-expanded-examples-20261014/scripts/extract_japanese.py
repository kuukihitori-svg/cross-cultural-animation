#!/usr/bin/env python3
"""Extract real Japanese sentence-task EEG, never synthetic waveforms.

Default is OFFLINE: only previously verified response caches may be read.
Use --download after the caller has network access. urllib retains inherited
proxy and CA settings and performs normal TLS verification. Each request has
a timeout of at most 15 seconds; a 25-second network budget allows resuming
this script in bounded invocations. No complete EDF is downloaded.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import math
import re
import signal
import sys
import time
import urllib.parse
import urllib.request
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


def extract_candidate(candidate, root, fetcher):
    record_key = candidate['japanese_recording']
    source_dir = root / 'source-records' / record_key
    source_dir.mkdir(parents=True, exist_ok=True)
    events_url = candidate['japanese_event_public_url']
    base = events_url.removesuffix('_events.tsv')
    events_body, events_http = fetcher.get(events_url, source_dir / 'events.tsv')
    eeg_body, eeg_http = fetcher.get(base + '_eeg.json', source_dir / 'eeg.json')
    channel_body, channels_http = fetcher.get(base + '_channels.tsv', source_dir / 'channels.tsv')
    metadata = json.loads(eeg_body)
    if metadata.get('SamplingFrequency') != FS:
        raise ValueError('Source eeg.json does not explicitly confirm native 1200 Hz')
    sample = int(candidate['japanese_sample'])
    events = read_tsv(events_body)
    selected = [row for row in events if row.get('trial_type') == 'covert'
                and int(row['sample']) == sample and row.get('value') == candidate['japanese_ASR_label']]
    if len(selected) != 1 or float(selected[0]['duration']) != 5:
        raise ValueError('Exact original 5-second covert event label/sample not found uniquely')
    event = selected[0]
    if candidate['shared_word'] not in event['value']:
        raise ValueError('Original ASR label no longer contains selected shared word')
    all_meta_channels = {row.get('name'): row for row in read_tsv(channel_body)}
    for label in ALL_LABELS:
        c = all_meta_channels.get(label)
        if not c or c.get('type') != 'EEG' or c.get('units') not in ('uV', 'µV'):
            raise ValueError(f'channels.tsv does not confirm {label} EEG in microvolts')
    edf_url = candidate['japanese_edf_public_url']
    header_body, header_http = fetcher.get(edf_url, source_dir / 'header.range.bin', (0, 65535))
    header = parse_edf_header(header_body)
    write_json(source_dir / 'header.parsed.json', header)
    spr = next(c['samples_per_record'] for c in header['channels'] if c['label'] == 'EEG001')
    first = sample // spr
    last = (sample + POINTS - 1) // spr
    if header['records'] >= 0 and last >= header['records']:
        raise ValueError('Selected excerpt exceeds real EDF record count')
    byte_first = header['header_bytes'] + first * header['record_bytes']
    byte_last = header['header_bytes'] + (last + 1) * header['record_bytes'] - 1
    destination = root / f"{candidate['id']}-{candidate['shared_word']}"
    destination.mkdir(parents=True, exist_ok=True)
    raw, range_http = fetcher.get(edf_url, destination / 'source-record-range.bin', (byte_first, byte_last))
    if header_http['content_range'].split('/')[-1] != range_http['content_range'].split('/')[-1]:
        raise ValueError('Header and excerpt source file lengths differ')
    original, calibrated, gains, tal_times = decode_excerpt(raw, header, first, last, sample)
    relative = np.arange(POINTS, dtype=np.float64) / FS
    npz_path = destination / 'japanese-all128.npz'
    np.savez_compressed(npz_path, raw_int16=original, physical_uV=calibrated,
                        time_relative_s=relative, absolute_sample_indices=np.arange(sample, sample + POINTS),
                        channel_labels=np.array(ALL_LABELS), gain_uV_per_count=gains,
                        physical_min=np.array([next(c['physical_min'] for c in header['channels'] if c['label'] == label)
                                               for label in ALL_LABELS]),
                        header_sha256=np.array(header['header_sha256']))
    # all128.npz retains the integers and full precision physical values.
    csv_path = destination / 'japanese-raw.csv'
    csv_indices = [ALL_LABELS.index(label) for label in CSV_LABELS]
    with csv_path.open('w', encoding='utf-8', newline='') as stream:
        writer = csv.writer(stream)
        writer.writerow(['time_s'] + [label + '_uV' for label in CSV_LABELS])
        for i in range(POINTS):
            writer.writerow([f'{relative[i]:.12f}'] + [f'{calibrated[j, i]:.9f}' for j in csv_indices])
    reloaded = np.loadtxt(csv_path, delimiter=',', skiprows=1)
    error = float(np.max(np.abs(reloaded[:, 1:].T - calibrated[csv_indices])))
    if len(reloaded) != POINTS or error > 5.3e-10 or np.max(np.abs(reloaded[:, 0] - relative)) > 5.1e-13:
        raise ValueError('CSV time or numeric serialization validation failed')
    manifest = {
        'status': 'extracted_actual_source_bytes', 'id': candidate['id'],
        'shared_word': candidate['shared_word'], 'event_original_row': event,
        'source_event_line': events.index(event) + 2,
        'ASR_label_provenance': 'author provided; no human listening or spelling verification claimed',
        'source_url': edf_url, 'recording': record_key,
        'source_metadata_git_commit': candidate['metadata_git_commit'],
        'exact_task_onset_sample': sample, 'exact_task_onset_seconds': sample / FS,
        'event_onset_rounding_error_seconds': float(event['onset']) - sample / FS,
        'native_sampling_hz': FS, 'native_points': POINTS, 'window_seconds_half_open': [0, 3],
        'native_channel_labels': list(ALL_LABELS), 'CSV_channels': list(CSV_LABELS),
        'fixed_display_channel': 'EEG001', 'reference_metadata': metadata.get('EEGReference'),
        'raw_integer_dtype': 'signed little-endian int16', 'physical_unit': 'microvolts',
        'calibration_formula': '(digital-digital_min)*(physical_max-physical_min)/(digital_max-digital_min)+physical_min',
        'gains_uV_per_count': {label: float(gains[ALL_LABELS.index(label)]) for label in CSV_LABELS},
        'no_added_filter_baseline_normalization_rereference_resampling_or_average': True,
        'EDF_C_record_timekeepers_seconds': tal_times, 'first_record': first, 'last_record': last,
        'source_range_start_byte': byte_first, 'source_range_end_byte': byte_last,
        'source_http': {'events': events_http, 'eeg_json': eeg_http, 'channels': channels_http,
                        'header': header_http, 'excerpt': range_http},
        'csv_max_serialization_rounding_error_uV': error,
        'files': {p.name: {'bytes': p.stat().st_size, 'sha256': sha256(p.read_bytes())}
                  for p in (csv_path, npz_path, destination / 'source-record-range.bin')},
        'whole_edf_downloaded_or_full_file_hashed': False,
        'word_specific_onset_known': False, 'electrode_anatomical_match_to_Chinese_Cz_claimed': False,
        'controlled_same_word_or_language_effect_claimed': False,
        'psychological_inner_speech_onset_independently_measured': False,
    }
    write_json(destination / 'japanese-extraction.json', manifest)
    return manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, default=Path(__file__).resolve().parent.parent)
    parser.add_argument('--candidates', type=Path)
    parser.add_argument('--download', action='store_true', help='Enable actual urllib downloads; otherwise offline cache only')
    parser.add_argument('--timeout', type=float, default=15)
    parser.add_argument('--network-budget', type=float, default=25, help='Seconds of request time per resumable invocation')
    parser.add_argument('--only', nargs='*', help='Candidate IDs; default all ten')
    args = parser.parse_args()
    if args.timeout <= 0 or args.timeout > 15:
        parser.error('--timeout must be in (0,15] seconds')
    data = json.loads((args.candidates or args.root / 'candidates.json').read_text(encoding='utf-8'))
    candidates = data['candidates']
    if args.only:
        candidates = [c for c in candidates if c['id'] in args.only]
        if len(candidates) != len(set(args.only)):
            parser.error('Unknown or duplicate candidate ID')
    root = args.root / 'japanese'
    root.mkdir(parents=True, exist_ok=True)
    fetcher = Fetcher(args.download, args.timeout, args.network_budget)
    completed, failures, deferred = [], [], []
    for candidate in candidates:
        try:
            result = extract_candidate(candidate, root, fetcher)
            completed.append({'id': candidate['id'], 'word': candidate['shared_word'],
                              'manifest': f"{candidate['id']}-{candidate['shared_word']}/japanese-extraction.json",
                              'points': result['native_points']})
        except Deferred as error:
            deferred.append({'id': candidate['id'], 'reason': str(error)})
            break
        except Exception as error:
            failures.append({'id': candidate['id'], 'error_type': type(error).__name__, 'message': str(error)})
            # Stop on a real failure instead of repeatedly trying a denied network.
            break
    status = {'created_at_utc': datetime.now(timezone.utc).isoformat(),
              'status': 'complete' if len(completed) == len(candidates) else 'incomplete',
              'network_enabled_by_flag': args.download,
              'HTTP_requests_started_this_invocation': fetcher.requests_started,
              'HTTP_requests_completed_this_invocation': fetcher.requests_completed,
              'request_seconds_this_invocation': fetcher.network_used,
              'candidate_count_this_invocation': len(candidates), 'completed': completed,
              'failures': failures, 'deferred': deferred,
              'not_a_download_or_waveform_success_without_saved_actual_source_evidence': True}
    write_json(root / 'invocation-status.json', status)
    print(json.dumps(status, ensure_ascii=False))
    return 0 if status['status'] == 'complete' else (3 if deferred else 2)


if __name__ == '__main__':
    sys.exit(main())
