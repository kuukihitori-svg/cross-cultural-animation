"""Check the byte bindings of the reviewed partial release, without regrading."""
from pathlib import Path
import argparse
import hashlib
import json
from datetime import datetime, timezone


def verify(root):
    library = root / '丽兹素材库'
    target = library / '统一校色/v1'
    load = lambda p: json.loads(p.read_text(encoding='utf-8-sig'))
    cache = {}
    def sha(p):
        p = Path(p).resolve()
        if p not in cache:
            with p.open('rb') as f:
                cache[p] = hashlib.file_digest(f, 'sha256').hexdigest()
        return cache[p]
    def same(p, expected):
        if sha(p) != expected:
            raise ValueError(f'File binding mismatch: {p}')
    progress = load(target / '审阅/处理进度.json')
    summaries = []
    for row in progress['passed_clips']:
        cid = row['id']
        mp = target / f'人物透明序列/{cid}/metadata.json'
        m = load(mp)
        same(mp, row['metadata_sha256'])
        same(library / f'人物透明序列/{cid}/metadata.json', m['source_metadata_sha256'])
        hp = target / m['manual_review_path']
        h = load(hp)
        rp = target / f'审阅/全帧/{cid}/manifest.json'
        r = load(rp)
        assert h['status'] == 'passed' and not h.get('unresolved_issues')
        assert h['reviewed_frames'] == list(range(1, row['frame_count'] + 1))
        same(mp, h['metadata_sha256']); same(rp, h['review_manifest_sha256'])
        assert r['sample_metadata_sha256'] == sha(mp)
        if m.get('config_path'):
            same(target / m['config_path'], m['config_sha256'])
        same(target / '参考/原始四视图.png', m['reference_sha256'])
        same(target / '参考/色彩锚点.json', m['palette_sha256'])
        for engine in m['engine_snapshot']['files']:
            same(target / engine['path'], engine['sha256'])
        for f in m['frames']:
            name = f'frame_{f["frame"]:06d}.png'
            same(target / f'人物透明序列/{cid}' / name, f['output_rgba_sha256'])
            same(library / f'人物透明序列/{cid}' / name, f['source_rgba_sha256'])
            for folder, expected in f['masks_sha256'].items():
                same(target / folder / cid / name, expected)
        for page in r['pages']:
            same(target / page['path'], page['sha256'])
        if m['generation'] == 'reuse_user_confirmed_v4':
            for item in h['prior_evidence']:
                same(library / item['path'], item['sha256'])
        else:
            assert {(x['path'], x['sha256']) for x in h['viewed_pages']} == {(x['path'], x['sha256']) for x in r['pages']}
        for item in h.get('viewed_native_details', []):
            same(target / item['path'], item['sha256'])
        audit = load(target / '审阅/交接/已验收核验汇总.json')
        previous = next(c for c in audit['clips'] if c['id'] == cid)
        assert previous['metadata_sha256'] == sha(mp) and previous['manual_review_sha256'] == sha(hp)
        for video in previous['videos'].values():
            same(target / video['path'], video['sha256'])
        summaries.append(dict(id=cid, frame_count=row['frame_count'], metadata_sha256=sha(mp),
            manual_review_sha256=sha(hp), review_manifest_sha256=sha(rp), status='reviewed_and_frozen'))
        print(cid, 'handoff bindings verified', flush=True)
    result = dict(status='passed', scope='partial_handoff_integrity_only',
        generated_at=datetime.now(timezone.utc).isoformat(),
        clip_count=len(summaries), frame_count=sum(c['frame_count'] for c in summaries),
        checked_file_count=len(cache), clips=summaries,
        note='Rechecked file hashes and previous strict audit evidence; this does not declare the remaining clips complete.')
    latest = load(target / '人物透明序列/LZ035/metadata.json')
    for engine in latest['engine_snapshot']['files']:
        same(root / 'tools' / engine['name'], engine['sha256'])
    result['checked_file_count'] = len(cache)
    dest = target / '审阅/交接/交接文件核验.json'
    dest.write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(result['status'], result['clip_count'], result['frame_count'], len(cache), flush=True)


if __name__ == '__main__':
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--root', type=Path, default=Path(__file__).resolve().parent.parent)
    verify(ap.parse_args().root.resolve())
