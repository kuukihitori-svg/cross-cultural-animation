"""Export all completed clips using the ProRes 4444 sample confirmed in Jianying."""
import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import shutil
import subprocess

import av
import imageio_ffmpeg
import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
LIB = ROOT / '丽兹素材库'
TARGET = LIB / '统一校色/v1'
WORK = ROOT / '任务拆分暂存/全44透明MOV'
STAGE = WORK / '视频'
DEST = Path('D:/丽兹全部修正透明MOV_44段')
PRIOR_PLAN = ROOT / '任务拆分暂存/全44视频汇总/视频汇总计划.json'
SAMPLE_REPORT = ROOT / '任务拆分暂存/剪映透明兼容测试/MOV样片核验.json'


def read(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))


def write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding='utf-8')


def sha(path):
    with path.open('rb') as handle:
        return hashlib.file_digest(handle, 'sha256').hexdigest()


def need(ok, message):
    if not ok:
        raise ValueError(message)


def export():
    source_plan = read(PRIOR_PLAN)
    source_manifest = {c['id']: c for c in read(LIB / '索引/manifest.json')['clips']}
    names = {c['id']: c['short_name'] for c in read(LIB / '索引/assets.json')['assets']}
    sample = read(SAMPLE_REPORT)
    sample_path = Path(sample['path'])
    need(sha(sample_path) == sample['sha256'], 'User-confirmed sample changed')
    expected_ids = {f'LZ{i:03d}' for i in range(1, 45)}
    need({r['id'] for r in source_plan['files']} == expected_ids, 'Completion manifest is incomplete')
    STAGE.mkdir(parents=True, exist_ok=True)
    need(shutil.disk_usage(ROOT).free > 5 * 1024**3, 'Not enough room for MOV exports')
    write(WORK / '剪映兼容确认.json', {
        'user_reply': '成功了', 'confirmed_sample': str(sample_path), 'sample_sha256': sample['sha256'],
        'format': 'MOV / ProRes 4444 / straight alpha',
        'scope': 'The user confirmed the sample overlays transparently in their Jianying installation. Export all 44 using those same settings.',
        'confirmation_recorded_at': datetime.now(timezone.utc).isoformat()})

    metadata = {}
    png_jobs = []
    for record in source_plan['files']:
        cid = record['id']
        path = Path(record['metadata_path'])
        need(sha(path) == record['metadata_sha256'], f'{cid}: completed source metadata changed')
        m = read(path)
        need(m['frame_count'] == source_manifest[cid]['frame_count'], f'{cid}: frame count differs')
        need([f['time_sec'] for f in m['frames']] == [f['time_sec'] for f in source_manifest[cid]['frames']],
             f'{cid}: source timeline differs')
        metadata[cid] = m
        for frame in m['frames']:
            p = path.parent / f"frame_{frame['frame']:06d}.png"
            png_jobs.append((p, frame['output_rgba_sha256']))

    def check_png(job):
        path, expected = job
        need(sha(path) == expected, f'Completed PNG hash changed: {path}')

    print(f'Checking source file integrity: {len(png_jobs)} completed PNGs...', flush=True)
    with ThreadPoolExecutor(max_workers=8) as pool:
        list(pool.map(check_png, png_jobs))
    print('Source file hashes passed; exporting 44 MOV clips with two workers.', flush=True)
    ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()

    def encode(record):
        cid = record['id']
        m = metadata[cid]
        source = source_manifest[cid]
        short_name = '白裙托掌' if cid == 'LZ014' else names[cid]
        filename = f'{cid}_{short_name}_透明.mov'
        need(not any(c in filename for c in '<>:"/\\|?*'), 'Unsafe filename')
        output = STAGE / filename
        proof_path = WORK / '编码记录' / f'{cid}.json'
        if output.exists() and proof_path.exists():
            existing = read(proof_path)
            need(existing['source_metadata_sha256'] == record['metadata_sha256'] and sha(output) == existing['sha256'],
                 f'{cid}: existing export does not match its completed source')
            return existing
        need(not output.exists(), f'Refusing to overwrite unverified export: {output}')
        if cid == 'LZ001':
            shutil.copy2(sample_path, output)
            need(sha(output) == sample['sha256'], 'Confirmed sample copy differs')
        else:
            lines = ['ffconcat version 1.0']
            for index, frame in enumerate(m['frames']):
                path = Path(record['metadata_path']).parent / f"frame_{frame['frame']:06d}.png"
                next_time = m['frames'][index + 1]['time_sec'] if index + 1 < len(m['frames']) else source['duration_sec']
                duration = next_time - frame['time_sec']
                need(duration > 0, f'{cid}: invalid frame duration')
                escaped = path.as_posix().replace("'", "'\\''")
                lines.extend([f"file '{escaped}'", 'option framerate 60', f'duration {duration:.9f}'])
            timing_path = WORK / '时间清单' / f'{cid}.ffconcat'
            timing_path.parent.mkdir(parents=True, exist_ok=True)
            timing_path.write_text('\n'.join(lines) + '\n', encoding='utf-8')
            command = [ffmpeg, '-hide_banner', '-loglevel', 'error', '-nostdin', '-n', '-safe', '0', '-f', 'concat',
                       '-i', str(timing_path), '-an', '-c:v', 'prores_ks', '-profile:v', '4', '-pix_fmt', 'yuva444p10le',
                       '-alpha_bits', '16', '-vendor', 'apl0', '-qscale:v', '5', '-threads', '4',
                       '-fps_mode', 'passthrough', '-enc_time_base', '1/60000', '-video_track_timescale', '60000',
                       '-movflags', '+faststart', str(output)]
            result = subprocess.run(command, capture_output=True)
            need(result.returncode == 0, f'{cid}: encoding failed: {result.stderr.decode(errors="replace")}')
        # Packet timing and one alpha sample validate this format export.
        # This does not reopen the completed colour/mask review.
        with av.open(str(output)) as container:
            stream = container.streams.video[0]
            codec = stream.codec_context.name
            pixel_format = stream.codec_context.format.name
            times = [float(p.pts * p.time_base) for p in container.demux(stream) if p.pts is not None]
            duration = float(container.duration / 1_000_000)
        expected = [f['time_sec'] for f in m['frames']]
        need(len(times) == len(expected), f'{cid}: encoded frame count differs')
        pts_error = max(abs(a - b) for a, b in zip(times, expected))
        need(pts_error <= 1 / 60000 + 1e-9 and abs(duration - source['duration_sec']) <= 0.002,
             f'{cid}: encoded timing differs')
        need(codec == 'prores' and pixel_format.startswith('yuva444'), f'{cid}: incorrect codec/alpha pixel format')
        first_path = Path(record['metadata_path']).parent / 'frame_000001.png'
        with Image.open(first_path) as image:
            reference_alpha = np.asarray(image.getchannel('A')).copy()
        raw = subprocess.run([ffmpeg, '-v', 'error', '-threads', '2', '-i', str(output), '-frames:v', '1',
                              '-pix_fmt', 'rgba', '-f', 'rawvideo', '-'], capture_output=True, check=True).stdout
        decoded = np.frombuffer(raw, np.uint8).reshape(*reference_alpha.shape, 4)[..., 3]
        outside = reference_alpha == 0
        inside = reference_alpha == 255
        need(outside.any() and inside.any(), f'{cid}: no alpha reference regions')
        need(np.all(decoded[outside] == 0) and np.all(decoded[inside] == 255), f'{cid}: sampled alpha was not retained')
        alpha_error = int(np.abs(decoded.astype(np.int16) - reference_alpha.astype(np.int16)).max())
        need(alpha_error <= 1, f'{cid}: alpha quantisation exceeded one 8-bit step')
        proof = {'id': cid, 'filename': filename, 'path': str(output), 'sha256': sha(output),
                 'bytes': output.stat().st_size, 'frame_count': len(times), 'codec': codec, 'pixel_format': pixel_format,
                 'duration_sec': duration, 'max_pts_error_sec': pts_error, 'sampled_alpha_frame': 1,
                 'sample_alpha_max_abs_error': alpha_error, 'transparent_exterior_max_alpha': int(decoded[outside].max()),
                 'opaque_interior_min_alpha': int(decoded[inside].min()),
                 'source_metadata_sha256': record['metadata_sha256'], 'completion_basis': record['completion_basis'],
                 'confirmed_sample_reused': cid == 'LZ001', 'status': 'format_export_verified'}
        write(proof_path, proof)
        return proof

    completed = []
    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(encode, record) for record in source_plan['files']]
        for future in as_completed(futures):
            proof = future.result()
            completed.append(proof)
            print(f"{len(completed)}/44 complete: {proof['id']} ({proof['bytes'] / 1_000_000:.1f} MB)", flush=True)
    completed.sort(key=lambda c: c['id'])
    need(sum(r['frame_count'] for r in completed) == 5204, 'Final frame total differs')
    write(WORK / '导出核验.json', {'status': 'passed', 'format': 'ProRes 4444 MOV with alpha',
        'clip_count': 44, 'frame_count': 5204, 'files': completed, 'destination': str(DEST),
        'total_bytes': sum(c['bytes'] for c in completed),
        'source_completion': {'existing_accepted': 43, 'user_confirmed_final_review_waived': ['LZ034']},
        'scope': 'Verified source file hashes, encoded packet timing and first-frame alpha; no new full-frame colour review.',
        'jianying_sample_confirmed_by_user': True, 'generated_at': datetime.now(timezone.utc).isoformat()})
    print('All 44 MOV exports ready for delivery.', flush=True)


def deliver():
    report = read(WORK / '导出核验.json')
    destination = Path(report['destination']).resolve()
    need(report['status'] == 'passed' and report['clip_count'] == 44, 'Export verification not complete')
    need(destination == DEST.resolve() and destination.parent == Path('D:/').resolve(), 'Invalid delivery root')
    need(not destination.exists(), f'Refusing to overwrite existing directory: {destination}')
    need(shutil.disk_usage(destination.parent).free > report['total_bytes'] + 512 * 1024**2, 'Insufficient free space')
    for item in report['files']:
        source = Path(item['path']).resolve()
        need(source.is_relative_to(STAGE) and source.is_file(), 'Source escaped MOV staging directory')
        need(Path(item['filename']).name == item['filename'] and item['filename'].endswith('.mov'), 'Invalid video name')
    destination.mkdir()

    def copy_one(item):
        out = destination / item['filename']
        shutil.copy2(item['path'], out)
        need(out.stat().st_size == item['bytes'] and sha(out) == item['sha256'], f"Copy mismatch: {item['id']}")
        return {**item, 'path': str(out), 'copy_sha256_verified': True}

    with ThreadPoolExecutor(max_workers=4) as pool:
        files = list(pool.map(copy_one, report['files']))
    need({p.name for p in destination.iterdir()} == {f['filename'] for f in files}, 'Unexpected destination content')
    report.update(files=files, delivered_at=datetime.now(timezone.utc).isoformat())
    write(WORK / 'D盘交付核验.json', report)
    print(json.dumps({k: v for k, v in report.items() if k != 'files'}, ensure_ascii=False, indent=2), flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--deliver', action='store_true')
    args = parser.parse_args()
    deliver() if args.deliver else export()
