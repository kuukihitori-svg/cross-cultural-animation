"""Merge five verified group01 clips into the latest shared progress.

Default is read-only, including no report or backup writes. --apply explicitly
enables one progress update, after saving its exact previous bytes. The five
handoffs must all pass sync_group01_delivery.validate; this is not a new pixel
audit, a browser render, a D-drive copy, or a GitHub upload.

The lock serializes cooperating users of this helper. Hash checks detect other
writers before replacement, but cannot provide CAS against a writer that ignores
the lock during the final check/replace interval. Coordinate that short interval.
"""
from pathlib import Path
import argparse
import copy
import datetime
import hashlib
import json
import os
import sys
import tempfile

sys.dont_write_bytecode = True
import sync_group01_delivery as delivery

PROGRESS = Path('审阅/处理进度.json')
GROUP_FIELDS = ('group01_completion_report', 'group01_completion_state')


def digest(data):
    return hashlib.sha256(data).hexdigest()


def parse(data):
    return json.loads(data.decode('utf-8-sig'))


def current(path):
    raw = path.read_bytes()
    return raw, parse(raw), digest(raw)


def ensure_unchanged(path, expected):
    if digest(path.read_bytes()) != expected:
        raise ValueError('Concurrent progress change detected; nothing replaced. Rerun against the latest file.')


def verified_records(root):
    """Validate all five without touching progress or modifying any artifacts."""
    results = delivery.validate(root)
    target = root / delivery.PART
    records, bindings = {}, []
    for cid in delivery.IDS:
        item = results[cid]
        strict = item['strict']
        sp = target / delivery.HANDOFF / f'{cid}_strict.json'
        report = delivery.READ(sp)
        matching = [row for row in report['clips'] if row['id'] == cid]
        if report['status'] != 'passed' or matching != [strict]:
            raise ValueError(f'{cid}: standalone strict report differs from the handoff')
        records[cid] = {
            'id': cid,
            'frame_count': strict['frame_count'],
            'metadata_sha256': strict['metadata_sha256'],
            'manual_review_sha256': strict['manual_review_sha256'],
            'strict_audit_path': sp.relative_to(target).as_posix(),
            'strict_audit_sha256': delivery.sha(sp),
        }
        bindings.extend([
            (target / delivery.HANDOFF / f'{cid}_完成交接.json', item['handoff_sha256']),
            (sp, records[cid]['strict_audit_sha256']),
            (target / strict['metadata_path'], strict['metadata_sha256']),
            (target / strict['manual_review_path'], strict['manual_review_sha256']),
            (target / strict['review_manifest_path'], strict['review_manifest_sha256']),
        ])
    return records, bindings


def completion_links(target, report, state, required=False):
    if bool(report) != bool(state):
        raise ValueError('Provide --completion-report and --completion-state together.')
    if required and not report:
        raise ValueError('--apply requires existing --completion-report and --completion-state paths relative to 统一校色/v1.')
    links, bindings = {}, []
    for key, value in zip(GROUP_FIELDS, (report, state)):
        if value is None:
            continue
        path = delivery.safe(target, value)
        if not path.is_file():
            raise ValueError(f'Missing group01 completion link: {path}')
        links[key] = path.relative_to(target).as_posix()
        bindings.append((path, delivery.sha(path)))
    return links, bindings


def merged_progress(progress, records, catalog, links):
    """Pure merge: keep other records and unknown fields, reject conflicts."""
    result = copy.deepcopy(progress)
    assets = catalog['assets']
    counts = {row['id']: row['frame_count'] for row in assets}
    if len(counts) != len(assets):
        raise ValueError('Duplicate catalog IDs')
    if progress['expected_clips'] != len(counts) or progress['expected_frames'] != sum(counts.values()):
        raise ValueError('Expected totals differ from the source catalog; reconcile explicitly.')
    if set(records) != set(delivery.IDS):
        raise ValueError('All five group01 records are required.')
    rows = result['passed_clips']
    passed = {}
    for row in rows:
        cid = row['id']
        if cid in passed or cid not in counts or row['frame_count'] != counts[cid]:
            raise ValueError(f'Duplicate, unknown or wrong-frame accepted record: {cid}')
        passed[cid] = row
    pending = progress['pending_clips']
    if len(set(pending)) != len(pending) or set(pending) - set(counts):
        raise ValueError('Duplicate or unknown pending IDs; reconcile explicitly.')
    added = []
    for cid in delivery.IDS:
        row = records[cid]
        if row['frame_count'] != counts[cid]:
            raise ValueError(f'{cid}: group01 frame count differs from catalog')
        if cid in passed:
            if passed[cid]['metadata_sha256'] != row['metadata_sha256']:
                raise ValueError(f'{cid}: already accepted with different metadata; refusing replacement')
            if (passed[cid].get('manual_review_sha256') is not None
                    and passed[cid]['manual_review_sha256'] != row['manual_review_sha256']):
                raise ValueError(f'{cid}: already accepted with different manual review; refusing replacement')
            # Keep unknown per-clip fields on an idempotent registration.
            passed[cid].update(copy.deepcopy(row))
        else:
            new = copy.deepcopy(row)
            rows.append(new)
            passed[cid] = new
            added.append(cid)
    result['passed_clip_count'] = len(passed)
    result['passed_frame_count'] = sum(row['frame_count'] for row in passed.values())
    result['pending_clips'] = [row['id'] for row in assets if row['id'] not in passed]
    result['pending_frame_count'] = sum(counts[cid] for cid in result['pending_clips'])
    result['generated_at'] = datetime.datetime.now(datetime.timezone.utc).isoformat()
    result.update(links)
    # In particular status, active_group, upload settings and latest_handoff_*
    # are preserved. Reaching 44 registrations is not permission to upload.
    return result, added


def describe(before, after, expected_sha, added, links, mode):
    return {
        'mode': mode,
        'source_progress_sha256': expected_sha,
        'added_ids': added,
        'already_registered_group01_ids': [cid for cid in delivery.IDS if cid not in added],
        'before': {key: before.get(key) for key in ('passed_clip_count', 'passed_frame_count', 'pending_frame_count')},
        'after': {key: after[key] for key in ('passed_clip_count', 'passed_frame_count', 'pending_frame_count', 'pending_clips')},
        'group01_completion_links': links,
        'preserved_latest_handoff_links': {key: before.get(key) for key in ('latest_handoff_report', 'latest_handoff_state')},
        'notes': [
            'Other groups, unknown fields, active_group and upload settings are preserved.',
            'Existing latest_handoff_* may still point to historical stop reports; this helper does not replace them.',
            'No browser render, D-drive copy, global audit summary edit, pixel audit or upload is performed.',
            'Coordinate the final replacement interval with writers that do not honor the merge lock.',
        ],
    }


def apply_merge(target, records, catalog, links, bindings, expected_sha=None):
    """Explicit write path only; no automatic retry on a concurrency conflict."""
    path = target / PROGRESS
    lock = path.with_name('.处理进度.merge.lock')
    lock_fd = os.open(lock, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    temporary = None
    try:
        os.write(lock_fd, f'group01 pid={os.getpid()}\n'.encode('ascii'))
        os.close(lock_fd)
        lock_fd = None
        # Read only now, after long artifact validation and acquiring the lock.
        raw, before, observed_sha = current(path)
        if expected_sha and expected_sha != observed_sha:
            raise ValueError('Progress differs from --expected-progress-sha256; no update attempted.')
        after, added = merged_progress(before, records, catalog, links)
        for bound_path, bound_sha in bindings:
            if delivery.sha(bound_path) != bound_sha:
                raise ValueError(f'Validation input changed: {bound_path}')
        ensure_unchanged(path, observed_sha)
        encoded = (json.dumps(after, ensure_ascii=False, indent=2) + '\n').encode('utf8')
        with tempfile.NamedTemporaryFile(mode='wb', prefix='.group01_progress_', suffix='.tmp', dir=path.parent, delete=False) as handle:
            temporary = Path(handle.name)
            handle.write(encoded)
            handle.flush()
            os.fsync(handle.fileno())
        stamp = datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%S.%fZ')
        backup = target / delivery.HANDOFF / '进度合并快照' / f'{stamp}_{observed_sha}.json'
        backup.parent.mkdir(parents=True, exist_ok=True)
        with backup.open('xb') as handle:
            handle.write(raw)
            handle.flush()
            os.fsync(handle.fileno())
        if delivery.sha(backup) != observed_sha:
            raise ValueError('Exact-byte backup verification failed; progress was not replaced.')
        # Last check follows temp and backup writes; never replace a newer state.
        ensure_unchanged(path, observed_sha)
        os.replace(temporary, path)
        temporary = None
        new_sha = digest(encoded)
        if digest(path.read_bytes()) != new_sha:
            raise ValueError('Progress changed after replacement; keep the newer file and inspect the saved snapshot. No rollback performed.')
        summary = describe(before, after, observed_sha, added, links, 'applied')
        summary.update(progress_sha256=new_sha, previous_snapshot=backup.relative_to(target).as_posix())
        return summary
    finally:
        if lock_fd is not None:
            os.close(lock_fd)
        if temporary is not None:
            temporary.unlink(missing_ok=True)
        lock.unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, default=Path(__file__).resolve().parent.parent)
    parser.add_argument('--apply', action='store_true', help='Explicitly save one merged progress file; default is read-only.')
    parser.add_argument('--completion-report', help='Existing group01 report, relative to 丽兹素材库/统一校色/v1; required for --apply.')
    parser.add_argument('--completion-state', help='Existing group01 state, relative to 丽兹素材库/统一校色/v1; required for --apply.')
    parser.add_argument('--expected-progress-sha256', help='Optional additional operator binding; stale values abort.')
    args = parser.parse_args()
    root = args.root.resolve()
    target = root / delivery.PART
    try:
        records, bindings = verified_records(root)
        catalog_path = root / '丽兹素材库/索引/assets.json'
        catalog_raw = catalog_path.read_bytes()
        catalog = parse(catalog_raw)
        bindings.append((catalog_path, digest(catalog_raw)))
        links, link_bindings = completion_links(target, args.completion_report, args.completion_state, args.apply)
        bindings.extend(link_bindings)
        if args.apply:
            summary = apply_merge(target, records, catalog, links, bindings, args.expected_progress_sha256)
        else:
            _, before, observed_sha = current(target / PROGRESS)
            if args.expected_progress_sha256 and args.expected_progress_sha256 != observed_sha:
                raise ValueError('Progress differs from --expected-progress-sha256; rerun with the latest state.')
            after, added = merged_progress(before, records, catalog, links)
            ensure_unchanged(target / PROGRESS, observed_sha)
            summary = describe(before, after, observed_sha, added, links, 'dry-run')
        print(json.dumps(summary, ensure_ascii=False, indent=2))
        return 0
    except (ValueError, KeyError, OSError, TypeError) as error:
        print('Group01 merge stopped: ' + str(error), file=sys.stderr)
        return 2


if __name__ == '__main__':
    raise SystemExit(main())
