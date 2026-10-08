"""Export the accepted LZ034 PNGs to ProRes 4444 MOV for desktop editors.

This only changes the delivery codec/container. It never edits accepted PNGs,
masks, colour recipes, the historical WebM, or shared acceptance progress.
"""
from pathlib import Path
from datetime import datetime, timezone
import hashlib
import json
import subprocess

import av
import imageio_ffmpeg
import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / '丽兹素材库/单段修正/LZ034/20261008_resume_v6'
CANDIDATE = OUT / '.cache/candidates/pass05_final'
FRAMES = CANDIDATE / '人物透明序列/LZ034'
META = FRAMES / 'metadata.json'
DEST = OUT / 'LZ034_剪映透明_ProRes4444.mov'
TEMP = OUT / '.cache/LZ034_剪映透明_ProRes4444.part.mov'
EXPECTED_META = 'fdd5d711b28011871c9b8438557080dc7b180154dc245ad70e4cda66d3901a09'
EXPECTED_WEBM = '02efda3d69cd92c998e256411db6a5f7d24042de07d5e427f36cf77d9d849368'


def sha(path):
    h = hashlib.sha256()
    with path.open('rb') as handle:
        for block in iter(lambda: handle.read(1048576), b''):
            h.update(block)
    return h.hexdigest()


def main():
    assert not DEST.exists(), 'Preserve an existing delivered MOV'
    assert sha(META) == EXPECTED_META
    assert sha(OUT / 'LZ034_透明.webm') == EXPECTED_WEBM
    meta = json.loads(META.read_text(encoding='utf-8'))
    assert len(meta['frames']) == 121
    for row in meta['frames']:
        assert sha(FRAMES / f'frame_{row["frame"]:06d}.png') == row['output_rgba_sha256']

    timing = CANDIDATE / '.cache/alpha/LZ034/timing.ffconcat'
    ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
    # Explicit RGB -> BT.709 conversion and matching tags avoid colour-matrix
    # ambiguity in an editing application. The alpha plane remains straight.
    command = [
        ffmpeg, '-hide_banner', '-loglevel', 'error', '-nostdin', '-n',
        '-safe', '0', '-f', 'concat', '-i', str(timing),
        '-an', '-sn', '-dn', '-frames:v', '121',
        '-vf', 'scale=in_range=full:out_range=tv:out_color_matrix=bt709',
        '-c:v', 'prores_ks', '-profile:v', '4', '-pix_fmt', 'yuva444p10le',
        '-alpha_bits', '16', '-vendor', 'apl0', '-tag:v', 'ap4h',
        '-color_primaries', 'bt709', '-color_trc', 'bt709',
        '-colorspace', 'bt709', '-color_range', 'tv', '-threads', '4',
        '-fps_mode', 'passthrough', '-enc_time_base', '1/60000',
        '-video_track_timescale', '60000', '-movflags', '+faststart', str(TEMP),
    ]
    print('Encoding original 121 RGBA PNGs to ProRes 4444 MOV...', flush=True)
    done = subprocess.run(command, capture_output=True)
    assert done.returncode == 0, done.stderr.decode(errors='replace')

    rows = []
    failures = []
    with av.open(str(TEMP)) as container:
        stream = container.streams.video[0]
        facts = {
            'codec': stream.codec_context.name,
            'codec_tag': stream.codec_context.codec_tag,
            'profile': stream.codec_context.profile,
            'pixel_format': stream.codec_context.format.name,
            'width': stream.codec_context.width,
            'height': stream.codec_context.height,
            'duration_seconds': container.duration / av.time_base,
            'time_base': str(stream.time_base),
            'audio_streams': len(container.streams.audio),
        }
        assert facts['codec'] == 'prores' and facts['codec_tag'] == 'ap4h'
        assert facts['profile'] == '4444' and 'yuva' in facts['pixel_format']
        for number, frame in enumerate(container.decode(video=0), 1):
            assert number <= 121
            row = meta['frames'][number - 1]
            with Image.open(FRAMES / f'frame_{number:06d}.png') as im:
                reference = np.array(im.convert('RGBA'))
            decoded = frame.to_ndarray(format='rgba')
            assert decoded.shape == reference.shape
            delta_alpha = np.abs(decoded[..., 3].astype(np.int16) - reference[..., 3].astype(np.int16))
            clear = reference[..., 3] == 0
            solid = reference[..., 3] == 255
            visible = reference[..., 3] > 32
            rgb_delta = np.abs(decoded[visible, :3].astype(np.int16) - reference[visible, :3].astype(np.int16))
            pts = float(frame.pts * frame.time_base)
            pts_error = abs(pts - row['time_sec'])
            check = {
                'frame': number, 'png_sha256': row['output_rgba_sha256'],
                'pts_sec': pts, 'source_pts_error_sec': pts_error,
                'max_alpha_error': int(delta_alpha.max()),
                'mean_alpha_error': float(delta_alpha.mean()),
                'nontransparent_background_pixels': int(np.count_nonzero(decoded[..., 3][clear])),
                'min_solid_alpha': int(decoded[..., 3][solid].min()),
                'visible_rgb_mae': float(rgb_delta.mean()),
            }
            check['passed'] = (
                check['max_alpha_error'] <= 1
                and check['nontransparent_background_pixels'] == 0
                and check['min_solid_alpha'] >= 254
                and check['visible_rgb_mae'] < 3
                and pts_error < 0.00002
            )
            rows.append(check)
            if not check['passed']:
                failures.append(check)
            if number % 30 == 0 or number == 121:
                print(f'MOV alpha, RGB and PTS checked: {number}/121', flush=True)
    assert len(rows) == 121
    assert sha(META) == EXPECTED_META
    assert sha(OUT / 'LZ034_透明.webm') == EXPECTED_WEBM
    report = {
        'clip_id': 'LZ034',
        'status': 'passed_all_121_decoded_frames' if not failures else 'failed',
        'checked_at': datetime.now(timezone.utc).isoformat(),
        'delivery_path': str(DEST), 'video_sha256': sha(TEMP),
        'video_bytes': TEMP.stat().st_size, 'facts': facts,
        'source': 'Accepted original RGBA PNGs, not decoded lossy WebM',
        'source_metadata_sha256': EXPECTED_META,
        'unchanged_webm_sha256': EXPECTED_WEBM,
        'alpha_representation': 'straight, encoded 16-bit alpha in ProRes 4444',
        'editor_target': 'User-confirmed desktop Jianying Pro',
        'jianying_application_import_tested': False,
        'source_artwork_masks_or_geometry_modified': False,
        'frames': rows, 'failures': failures, 'command': command,
        'script_sha256': sha(Path(__file__)),
        'format_references': [
            'https://support.huaweicloud.com/metastudio_faq/metastudio_04_0032.html',
            'https://ffmpeg.org/ffmpeg-codecs.html#ProRes',
        ],
    }
    rp = OUT / '剪映MOV透明验证.json'
    assert not rp.exists()
    rp.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    assert not failures, json.dumps(failures[:3], ensure_ascii=False)
    TEMP.replace(DEST)
    print(json.dumps({
        'video': str(DEST), 'bytes': DEST.stat().st_size,
        'video_sha256': sha(DEST), 'report_sha256': sha(rp),
        'facts': facts, 'decoded_frames': len(rows),
        'max_alpha_error': max(r['max_alpha_error'] for r in rows),
        'max_rgb_mae': max(r['visible_rgb_mae'] for r in rows),
        'max_pts_error': max(r['source_pts_error_sec'] for r in rows),
    }, ensure_ascii=False), flush=True)


if __name__ == '__main__':
    main()
