"""Read every delivered task file and verify the frozen package manifest."""
from pathlib import Path
import argparse, datetime, hashlib, json

def sha(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()

def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--destination', type=Path, default=Path('D:/丽兹校色任务'))
    args = ap.parse_args()
    root = Path(__file__).resolve().parent.parent
    handoff = root/'丽兹素材库/统一校色/v1/审阅/交接'
    plan_path = handoff/'四组任务打包计划.json'
    plan = json.loads(plan_path.read_text(encoding='utf8'))
    reports = []
    for group in plan['groups']:
        folder = (args.destination/group['name']).resolve()
        manifest_path = folder/'任务包清单.json'
        assert sha(manifest_path) == group['package_manifest_sha256'], folder
        manifest = json.loads(manifest_path.read_text(encoding='utf8'))
        assert manifest['ids'] == group['ids']
        size = 0
        for entry in manifest['files']:
            file = (folder/entry['path']).resolve()
            assert file.is_relative_to(folder), file
            assert file.stat().st_size == entry['bytes'], file
            assert sha(file) == entry['sha256'], file
            size += entry['bytes']
        assert len(manifest['files']) == manifest['file_count']
        assert size == manifest['total_bytes']
        reports.append({'name':group['name'], 'path':str(folder), 'ids':group['ids'],
                        'frame_count':group['frame_count'], 'file_count':len(manifest['files']),
                        'total_bytes':size, 'manifest_sha256':sha(manifest_path), 'status':'passed'})
        print(group['name'], len(manifest['files']), 'files passed', flush=True)
    result = {'status':'passed', 'checked_at':datetime.datetime.now(datetime.timezone.utc).isoformat(),
              'plan_sha256':sha(plan_path), 'method':'Every file read and matched against frozen SHA256 and byte size.',
              'groups':reports}
    (handoff/'四组D盘交付核验.json').write_text(json.dumps(result, ensure_ascii=False, indent=2)+'\n', encoding='utf8')
    print('D-drive task delivery verified', sum(r['file_count'] for r in reports), flush=True)

if __name__ == '__main__':
    main()
