"""Encode a single ProRes 4444 alpha sample for testing in Jianying."""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import subprocess

import av
import imageio_ffmpeg
import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
LIB = ROOT / '丽兹素材库'
TARGET = LIB / '统一校色/v1'
WORK = ROOT / '任务拆分暂存/剪映透明兼容测试'
OUTPUT = ROOT / '剪映透明MOV测试/LZ001_侧身托掌讲解_透明ProRes4444.mov'


def read(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))


def digest(path):
    with path.open('rb') as handle:
        return hashlib.file_digest(handle, 'sha256').hexdigest()


def main():
    cid = 'LZ001'
    metadata = read(TARGET / '人物透明序列' / cid / 'metadata.json')
    source = next(c for c in read(LIB / '索引/manifest.json')['clips'] if c['id'] == cid)
    output_parent = OUTPUT.parent
    if OUTPUT.exists():
        raise FileExistsError(OUTPUT)
    WORK.mkdir(parents=True, exist_ok=True)
    output_parent.mkdir(parents=True, exist_ok=True)
    timing = ['ffconcat version 1.0']
    for index, frame in enumerate(metadata['frames']):
        path = TARGET / '人物透明序列' / cid / f"frame_{frame['frame']:06d}.png"
        if digest(path) != frame['output_rgba_sha256']:
            raise ValueError(f"Changed accepted PNG {frame['frame']}")
        end = metadata['frames'][index + 1]['time_sec'] if index + 1 < len(metadata['frames']) else source['duration_sec']
        duration = end - frame['time_sec']
        if duration <= 0:
            duration = 1 / 60
        escaped = path.as_posix().replace("'", "'\\''")
        timing.extend([f"file '{escaped}'", 'option framerate 60', f'duration {duration:.9f}'])
    timing_path = WORK / 'LZ001.ffconcat'
    timing_path.write_text('\n'.join(timing) + '\n', encoding='utf-8')
    ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
    command = [ffmpeg, '-hide_banner', '-loglevel', 'error', '-nostdin', '-n', '-safe', '0', '-f', 'concat',
               '-i', str(timing_path), '-an', '-c:v', 'prores_ks', '-profile:v', '4', '-pix_fmt', 'yuva444p10le',
               '-alpha_bits', '16', '-vendor', 'apl0', '-qscale:v', '5', '-threads', '4',
               '-fps_mode', 'passthrough', '-enc_time_base', '1/60000', '-video_track_timescale', '60000',
               '-movflags', '+faststart', str(OUTPUT)]
    print('Encoding one alpha MOV sample from accepted PNGs...', flush=True)
    subprocess.run(command, check=True)
    # Check timing from encoded packets, without decoding every video frame.
    with av.open(str(OUTPUT)) as container:
        stream = container.streams.video[0]
        codec = stream.codec_context.name
        pixel_format = stream.codec_context.format.name
        times = [float(p.pts * p.time_base) for p in container.demux(stream) if p.pts is not None]
        duration = float(container.duration / 1_000_000)
    expected = [r['time_sec'] for r in metadata['frames']]
    assert len(times) == len(expected) == 121
    error = max(abs(a - b) for a, b in zip(times, expected))
    assert error <= 1 / 60000 + 1e-9
    assert abs(duration - source['duration_sec']) <= 0.002
    # The one-frame sample proves actual transparent exterior, not just a tag.
    first = np.asarray(Image.open(TARGET / '人物透明序列/LZ001/frame_000001.png'))
    raw = subprocess.run([ffmpeg, '-v', 'error', '-i', str(OUTPUT), '-frames:v', '1',
                          '-pix_fmt', 'rgba', '-f', 'rawvideo', '-'], capture_output=True, check=True).stdout
    decoded = np.frombuffer(raw, np.uint8).reshape(first.shape)
    exterior = first[..., 3] == 0
    interior = first[..., 3] == 255
    alpha = decoded[..., 3]
    assert np.all(alpha[exterior] == 0) and np.all(alpha[interior] == 255)
    report = {'status': 'sample_export_verified_awaiting_jianying_import_test', 'path': str(OUTPUT),
              'sha256': digest(OUTPUT), 'bytes': OUTPUT.stat().st_size, 'codec': codec, 'pixel_format': pixel_format,
              'frame_count_from_packets': len(times), 'duration_sec': duration, 'max_pts_error_sec': error,
              'sampled_frame': 1, 'transparent_exterior_max_alpha': int(alpha[exterior].max()),
              'opaque_interior_min_alpha': int(alpha[interior].min()),
              'sample_alpha_max_abs_error': int(np.abs(alpha.astype(np.int16) - first[..., 3].astype(np.int16)).max()),
              'jianying_compatibility': 'Not yet verified in the user application',
              'generated_at': datetime.now(timezone.utc).isoformat()}
    (WORK / 'MOV样片核验.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps(report, ensure_ascii=False, indent=2), flush=True)


if __name__ == '__main__':
    main()
