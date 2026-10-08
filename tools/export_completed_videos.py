"""Export only the 24 accepted transparent videos, without transcoding."""
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
import shutil

ROOT = Path(__file__).resolve().parents[1]
SOURCE = Path('D:/丽兹已完成素材_24段').resolve()
DESTINATION = Path('D:/丽兹已完成视频_24段').resolve()


def read(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))


def main():
    catalog = read(SOURCE / '已完成片段清单.json')
    manifest = {x['path']: x for x in read(SOURCE / '文件校验清单.json')['files']}
    progress = read(ROOT / '丽兹素材库/统一校色/v1/审阅/处理进度.json')
    assert {c['id'] for c in catalog['clips']} == {c['id'] for c in progress['passed_clips']}
    assert catalog['clip_count'] == len(catalog['clips']) == 24
    assert DESTINATION.parent == Path('D:/').resolve()
    if DESTINATION.exists():
        raise FileExistsError(f'Refusing to overwrite {DESTINATION}')
    jobs = []
    for clip in catalog['clips']:
        relative = '丽兹素材库/' + clip['alpha_video']
        source = (SOURCE / relative).resolve()
        assert source.is_relative_to(SOURCE) and source.is_file() and source.suffix == '.webm'
        name = '白裙托掌' if clip['id'] == 'LZ014' else clip['short_name']
        filename = f"{clip['id']}_{name}_校色.webm"
        assert not any(ch in filename for ch in '<>:"/\\|?*')
        jobs.append((source, filename, manifest[relative]))
    assert len({filename for _, filename, _ in jobs}) == 24
    DESTINATION.mkdir()

    def copy_video(job):
        source, filename, expected = job
        output = DESTINATION / filename
        shutil.copy2(source, output)
        with output.open('rb') as handle:
            digest = hashlib.file_digest(handle, 'sha256').hexdigest()
        assert digest == expected['sha256'] and output.stat().st_size == expected['bytes'], filename
        return {'filename': filename, 'sha256': digest, 'bytes': expected['bytes']}

    with ThreadPoolExecutor(max_workers=4) as pool:
        files = list(pool.map(copy_video, jobs))
    assert len(list(DESTINATION.iterdir())) == 24
    report = {'status': 'passed', 'destination': str(DESTINATION), 'video_count': len(files),
              'total_bytes': sum(f['bytes'] for f in files), 'format': 'transparent WebM',
              'transcoded': False, 'files': files}
    report_dir = ROOT / '任务拆分暂存/已完成24段交付'
    report_dir.mkdir(parents=True, exist_ok=True)
    (report_dir / '仅视频导出核验.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps({k: v for k, v in report.items() if k != 'files'}, ensure_ascii=False), flush=True)


if __name__ == '__main__':
    main()
