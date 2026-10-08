"""Collect all 44 completed alpha videos; preserve the LZ034 review waiver."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import shutil

ROOT = Path(__file__).resolve().parents[1]
LIB = ROOT / '丽兹素材库'
TARGET = LIB / '统一校色/v1'
DEST = Path('D:/丽兹全部修正透明视频_44段')
WORK = ROOT / '任务拆分暂存/全44视频汇总'
PLAN = WORK / '视频汇总计划.json'


def read(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))


def sha(path):
    with path.open('rb') as handle:
        return hashlib.file_digest(handle, 'sha256').hexdigest()


def need(ok, message):
    if not ok:
        raise ValueError(message)


def write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding='utf-8')


def prepare():
    need(not DEST.exists(), f'Refusing to overwrite existing directory: {DEST}')
    progress_path = TARGET / '审阅/处理进度.json'
    progress = read(progress_path)
    accepted = {r['id']: r for r in progress['passed_clips']}
    confirmed = {r['id']: r for r in progress['user_confirmed_completed_clips']}
    expected = {f'LZ{i:03d}' for i in range(1, 45)}
    need(set(accepted).isdisjoint(confirmed) and set(accepted) | set(confirmed) == expected,
         'Completion coverage is not exactly LZ001–LZ044')
    need(len(accepted) == 43 and set(confirmed) == {'LZ034'}, 'Completion policy changed')
    catalog = {c['id']: c for c in read(LIB / '索引/assets.json')['assets']}
    read(LIB / '索引/transitions.json')  # No transition rendering or editing in this export.
    old_summary_path = TARGET / '审阅/交接/已验收核验汇总.json'
    old_summary = read(old_summary_path)
    need(old_summary['status'] == 'passed', 'Historical audit summary is not passed')
    old_audits = {c['id']: c for c in old_summary['clips']}
    jobs = []
    for cid in sorted(expected):
        record = accepted.get(cid, confirmed.get(cid))
        mp = TARGET / '人物透明序列' / cid / 'metadata.json'
        need(sha(mp) == record['metadata_sha256'], f'{cid}: final metadata differs from completion record')
        metadata = read(mp)
        if cid in accepted:
            if record.get('strict_audit_path'):
                audit_path = TARGET / record['strict_audit_path']
                need(sha(audit_path) == record['strict_audit_sha256'], f'{cid}: changed audit')
                audit_document = read(audit_path)
                need(audit_document['status'] == 'passed', f'{cid}: audit is not passed')
                audit = next(c for c in audit_document['clips'] if c['id'] == cid)
            else:
                audit_path = old_summary_path
                audit = old_audits[cid]
            need(audit['status'] == 'passed' and audit['metadata_sha256'] == record['metadata_sha256'],
                 f'{cid}: accepted audit metadata binding differs')
            need(sha(TARGET / audit['manual_review_path']) == audit['manual_review_sha256'],
                 f'{cid}: accepted manual review binding differs')
            video = audit['videos']['alpha_video']
            basis = 'existing_review_and_strict_acceptance'
        else:
            need(record['status'] == 'completed_by_user_confirmation' and record['review_status'] == 'waived_by_user',
                 'LZ034 user-confirmed completion must remain explicitly distinguished')
            video = next(v for v in record['videos'] if v['role'] == 'alpha_video')
            audit_path = progress_path
            basis = 'user_confirmed_completion_final_review_waived'
        need(video['path'] == metadata['alpha_video'], f'{cid}: final video path differs')
        # Read the existing alpha-export proof; do not start a new pixel/video review.
        validation = metadata['alpha_video_validation']
        need(validation.get('alpha_verified') is True and validation.get('pixel_format') == 'yuva420p',
             f'{cid}: existing transparent export evidence is absent')
        source = (TARGET / video['path']).resolve()
        need(source.is_relative_to(TARGET) and source.suffix.lower() == '.webm' and source.is_file(),
             f'{cid}: invalid source video')
        need(sha(source) == video['sha256'], f'{cid}: video differs from completed version')
        name = '白裙托掌' if cid == 'LZ014' else catalog[cid]['short_name']
        filename = f'{cid}_{name}_校色.webm'
        need(not any(c in filename for c in '<>:"/\\|?*'), 'Unsafe filename')
        jobs.append({'id': cid, 'source': str(source), 'filename': filename,
                     'bytes': source.stat().st_size, 'sha256': video['sha256'],
                     'frame_count': metadata['frame_count'], 'metadata_path': str(mp),
                     'metadata_sha256': record['metadata_sha256'], 'completion_basis': basis,
                     'completion_evidence': str(audit_path), 'existing_alpha_validation': validation})
    need(sum(j['frame_count'] for j in jobs) == 5204, 'Unexpected total frame count')
    plan = {'destination': str(DEST), 'created_at': datetime.now(timezone.utc).isoformat(),
            'video_count': 44, 'frame_count': 5204, 'accepted_count': 43, 'user_confirmed_count': 1,
            'user_confirmed_ids': ['LZ034'], 'source_progress_sha256': sha(progress_path),
            'format': 'WebM VP9 with alpha', 'transcoded': False, 'files': jobs}
    write(PLAN, plan)
    print(f"Ready: 44 alpha videos, {sum(j['bytes'] for j in jobs)} bytes. Destination: {DEST}", flush=True)


def export():
    plan = read(PLAN)
    destination = Path(plan['destination']).resolve()
    need(destination == DEST.resolve() and destination.parent == Path('D:/').resolve(), 'Unexpected output directory')
    need(not destination.exists(), f'Refusing to overwrite: {destination}')
    need(len(plan['files']) == 44 and len({j['filename'] for j in plan['files']}) == 44, 'Invalid copy manifest')
    for job in plan['files']:
        source = Path(job['source']).resolve()
        need(source.is_relative_to(TARGET) and source.is_file(), 'Source escaped project output')
        need(Path(job['filename']).name == job['filename'], 'Unsafe output name')
        need(sha(Path(job['metadata_path'])) == job['metadata_sha256'], f"{job['id']}: completion changed")
    destination.mkdir()

    def copy_one(job):
        output = destination / job['filename']
        shutil.copy2(job['source'], output)
        need(output.stat().st_size == job['bytes'] and sha(output) == job['sha256'],
             f"{job['id']}: copied video integrity failed")
        return {**job, 'output': str(output), 'copy_sha256_verified': True}

    with ThreadPoolExecutor(max_workers=4) as pool:
        copied = list(pool.map(copy_one, plan['files']))
    need({p.name for p in destination.iterdir()} == {j['filename'] for j in copied}, 'Unexpected directory contents')
    report = {k: v for k, v in plan.items() if k != 'files'}
    report.update({'status': 'passed', 'verified_at': datetime.now(timezone.utc).isoformat(),
                   'files': copied, 'total_bytes': sum(j['bytes'] for j in copied),
                   'verification_scope': 'File hashes only, using existing completion and alpha-export records. No new full-frame or full-video review.'})
    write(WORK / '透明视频汇总核验.json', report)
    print(json.dumps({k: v for k, v in report.items() if k != 'files'}, ensure_ascii=False, indent=2), flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--copy', action='store_true')
    args = parser.parse_args()
    export() if args.copy else prepare()
