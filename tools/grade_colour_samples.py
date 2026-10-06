#!/usr/bin/env python3
"""Non-destructive, material-masked RGB pilots. No generated or interpolated frames."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
from datetime import datetime, timezone
from pathlib import Path

import av
import cv2
import imageio_ffmpeg
import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageOps

from colour_material_masks import MATERIALS, make_masks
from colour_reference_palette import reference_target_lab, srgb_to_lab
from matte_characters import concat_timing, make_alpha_webm

STRENGTH = {'hair_crown': .82, 'hair_mid': .82, 'hair_tips': .78,
            'jacket': .94, 'skirt': .88, 'cuffs': .78, 'gloves': .94,
            'brown_boot': 1., 'navy_boot': 1.}
XYZ_TO_RGB = np.array([[3.2404542, -1.5371385, -.4985314],
                       [-.9692660, 1.8760108, .0415560],
                       [.0556434, -.2040259, 1.0572252]], dtype=np.float32)
LABEL_COLOURS = [(0, 0, 0), (120, 90, 170), (194, 151, 214), (188, 186, 231),
                 (86, 50, 130), (225, 218, 238), (237, 214, 242), (83, 49, 59),
                 (77, 51, 48), (53, 63, 96)]


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')


def smoothstep(lo, hi, value):
    t = np.clip((value-lo)/(hi-lo), 0, 1)
    return t*t*(3-2*t)


def lab_to_linear(lab):
    fy = (lab[..., 0]+16)/116
    f = np.stack((fy+lab[..., 1]/500, fy, fy-lab[..., 2]/200), axis=-1)
    delta = 6/29
    xyz = np.where(f > delta, f**3, 3*delta**2*(f-4/29))
    xyz *= np.array([.95047, 1., 1.08883], dtype=np.float32)
    return xyz @ XYZ_TO_RGB.T


def linear_to_uint8(linear):
    linear = np.clip(linear, 0, 1)
    gamma = np.where(linear <= .0031308, 12.92*linear,
                     1.055*np.power(linear, 1/2.4)-.055)
    return np.rint(np.clip(gamma, 0, 1)*255).astype(np.uint8)


def grade(rgb, alpha, masks):
    """Modify eligible chroma only; unmasked RGB and every alpha byte stay intact."""
    output = rgb.copy()
    visible = alpha > 0
    ys, xs = np.where(visible)
    box = (int(xs.min()), int(ys.min()), int(xs.max())+1, int(ys.max())+1)
    x0, y0, x1, y1 = box
    source = rgb[y0:y1, x0:x1]
    lab = cv2.cvtColor(source.astype(np.float32)/255, cv2.COLOR_RGB2LAB)
    L, ab = lab[..., 0], lab[..., 1:]
    residual = ab-cv2.GaussianBlur(ab, (0, 0), 1.2)
    delta = np.zeros_like(ab)
    effective = np.zeros(L.shape, np.float32)
    protected = masks['protected_gold'][y0:y1, x0:x1] > .08
    for name, threshold in (('protected_skin', .08), ('protected_face', .10), ('protected_white_bow', .10)):
        if name in masks:
            protected |= masks[name][y0:y1, x0:x1] > threshold
    labels = np.zeros(L.shape, np.uint8)
    strongest = np.zeros(L.shape, np.float32)
    details = {}
    for index, material in enumerate(MATERIALS, 1):
        weight = masks[material][y0:y1, x0:x1].copy()
        weight[weight < .06] = 0
        weight[protected] = 0
        target = reference_target_lab(material, L)+.40*residual
        difference = target-ab
        distance = np.linalg.norm(difference, axis=-1)
        weight *= STRENGTH[material]*smoothstep(2., 10., distance)*smoothstep(8., 17., L)
        weight[alpha[y0:y1, x0:x1] == 0] = 0
        delta += difference*weight[..., None]
        effective += weight
        better = weight > strongest
        labels[better] = index
        strongest[better] = weight[better]
        selected = weight > .1
        details[material] = {'effective_pixels_gt_01': int(selected.sum()),
                             'source_to_reference_ab_mean': float(distance[selected].mean()) if selected.any() else 0.}
    active = (effective > .02) & (np.linalg.norm(delta, axis=-1) > .3)
    altered = lab.copy()
    altered[..., 1:] += delta
    linear = lab_to_linear(altered)
    attenuation = np.ones(L.shape, np.float32)
    bad = ((linear < -1e-5) | (linear > 1.00001)).any(axis=-1) & active
    attenuated_count = int(bad.sum())
    for _ in range(7):
        if not bad.any():
            break
        attenuation[bad] *= .65
        altered[..., 1:] = ab+delta*attenuation[..., None]
        linear = lab_to_linear(altered)
        bad = ((linear < -1e-5) | (linear > 1.00001)).any(axis=-1) & active
    active[bad] = False
    converted = linear_to_uint8(linear)
    roi = output[y0:y1, x0:x1]
    roi[active] = converted[active]
    changed = np.any(output != rgb, axis=-1)
    assert not np.any(changed & ~visible), 'Transparent RGB was changed'
    local_changed = changed[y0:y1, x0:x1]
    assert not np.any(local_changed & protected), 'Protected face, skin, bow or gold was changed'
    if changed.any():
        source_L = srgb_to_lab(rgb[changed])[:, 0]
        result_L = srgb_to_lab(output[changed])[:, 0]
        error = np.abs(result_L-source_L)
        mean_error, max_error = float(error.mean()), float(error.max())
        if max_error > 2.0:
            raise ValueError(f'Lightness preservation exceeded limit: {max_error}')
    else:
        mean_error = max_error = 0.
    applied_labels = np.zeros(alpha.shape, np.uint8)
    labels[~local_changed] = 0
    applied_labels[y0:y1, x0:x1] = labels
    stats = {'changed_rgb_pixels': int(changed.sum()), 'lightness_abs_mean': mean_error,
             'lightness_abs_max': max_error, 'gamut_attenuated_pixels': attenuated_count,
             'protected_colour_pixels': int(protected.sum()),
             'protected_face_skin_bow_gold_unchanged': True, 'transparent_rgb_unchanged': True,
             'material_correction': details}
    return output, applied_labels, stats


def checker(size):
    width, height = size
    yy, xx = np.indices((height, width))
    v = np.where(((xx//18+yy//18) % 2)[..., None], 227, 244)
    rgb = np.repeat(v, 3, axis=2).astype(np.uint8)
    return Image.fromarray(rgb).convert('RGBA')


def union_crop(metadata):
    t = metadata['transform']
    s, translation, box = t['scale'], t['translation'], t['union_bbox']
    width, height = t['canvas_size']
    return (max(0, int(box[0]*s+translation[0])-18), max(0, int(box[1]*s+translation[1])-18),
            min(width, int(np.ceil(box[2]*s+translation[0]))+18),
            min(height, int(np.ceil(box[3]*s+translation[1]))+18))


def comparison(source, corrected, box, cid, number, pts):
    panel_size = (512, 696)
    canvas = Image.new('RGB', (1024, 736), (248, 249, 252))
    draw = ImageDraw.Draw(canvas)
    font = ImageFont.truetype('C:/Windows/Fonts/msyh.ttc', 19)
    for i, (im, title) in enumerate(((source, '原透明人物'), (corrected, '局部校色样片'))):
        thumb = ImageOps.contain(im.crop(box), panel_size, Image.Resampling.LANCZOS)
        panel = checker(panel_size)
        panel.alpha_composite(thumb, ((512-thumb.width)//2, (696-thumb.height)//2))
        canvas.paste(panel.convert('RGB'), (i*512, 40))
        draw.text((i*512+16, 8), title, fill=(45, 38, 65), font=font)
    draw.text((744, 10), f'{cid} #{number:06d}  {pts:.3f}s', fill=(83, 75, 99), font=font)
    return canvas


def encode_comparison(sample, library, clip):
    ident = clip['id']
    cache = sample/'.cache'/'comparison'/ident
    timing = cache/'timing.ffconcat'
    runtime_clip = dict(clip, source_path=str((library/clip['original_path']).resolve()))
    concat_timing(runtime_clip, cache, [f'frame_{n:06d}.jpg' for n in range(1, clip['frame_count']+1)], timing)
    dest = sample/'视频'/f'{ident}_对照.mp4'
    dest.parent.mkdir(parents=True, exist_ok=True)
    temp = dest.with_suffix('.tmp.mp4')
    command = [imageio_ffmpeg.get_ffmpeg_exe(), '-hide_banner', '-loglevel', 'error', '-y', '-safe', '0',
               '-f', 'concat', '-i', str(timing), '-an', '-c:v', 'libx264', '-preset', 'veryfast',
               '-crf', '18', '-pix_fmt', 'yuv420p', '-fps_mode', 'passthrough', '-enc_time_base', '1/1000',
               '-movflags', '+faststart', str(temp)]
    result = subprocess.run(command, capture_output=True)
    if result.returncode:
        raise RuntimeError(result.stderr.decode(errors='replace'))
    with av.open(str(temp)) as c:
        decoded = [float(f.pts*f.time_base) for f in c.decode(video=0)]
    expected = [f['time_sec'] for f in clip['frames']]
    assert len(decoded) == len(expected)
    error = max(abs(a-b) for a, b in zip(decoded, expected))
    assert error <= .0011, error
    os.replace(temp, dest)
    return dest.relative_to(sample).as_posix(), {'decoded_frame_count': len(decoded), 'max_source_pts_error_sec': error}


def process(library, sample, clip, draft_only=False):
    ident = clip['id']
    base = library/'人物透明序列'/ident
    base_meta = json.loads((base/'metadata.json').read_text(encoding='utf-8'))
    assert base_meta['status'] == 'complete'
    output = sample/'人物透明序列'/ident
    masks_dir = sample/'应用蒙版'/ident
    preview = sample/'预览'
    cache = sample/'.cache'/'comparison'/ident
    for path in (output, masks_dir, preview, cache):
        path.mkdir(parents=True, exist_ok=True)
    box = union_crop(base_meta)
    state, records = None, []
    keyframes = {1, 31, 45, 57, 61, 91, 106, clip['frame_count']}
    config_sha = sha(sample/'蒙版配置.json')
    script_sha = sha(Path(__file__).with_name('colour_material_masks.py'))
    for frame in clip['frames']:
        number = frame['frame']
        if draft_only and number not in keyframes:
            continue
        source_path = base/f'frame_{number:06d}.png'
        source_sha = sha(source_path)
        with Image.open(source_path) as im:
            source = im.convert('RGBA')
            array = np.asarray(source)
        masks, state, diagnostics = make_masks(array[..., :3], array[..., 3], ident, number, state)
        rgb, labels, stats = grade(array[..., :3], array[..., 3], masks)
        result = np.dstack((rgb, array[..., 3]))
        assert np.array_equal(result[..., 3], array[..., 3])
        corrected = Image.fromarray(result, 'RGBA')
        image = comparison(source, corrected, box, ident, number, frame['time_sec'])
        if number in keyframes:
            image.save(preview/f'{ident}_{number:06d}_对照.jpg', quality=95, subsampling=0)
        if draft_only:
            print(f'Draft {ident} #{number}: {stats["changed_rgb_pixels"]} local pixels', flush=True)
            continue
        target = output/f'frame_{number:06d}.png'
        corrected.save(target, compress_level=6)
        label_image = Image.fromarray(labels).convert('P')
        flat_palette = [c for colour in LABEL_COLOURS for c in colour]
        label_image.putpalette(flat_palette+[0]*(768-len(flat_palette)))
        label_image.save(masks_dir/f'frame_{number:06d}.png', compress_level=9, transparency=0)
        image.save(cache/f'frame_{number:06d}.jpg', quality=95, subsampling=0)
        record = {'frame': number, 'time_sec': frame['time_sec'], 'source_rgba_sha256': source_sha,
                  'sample_rgba_sha256': sha(target), 'alpha_sha256': hashlib.sha256(array[..., 3].tobytes()).hexdigest(),
                  'alpha_pixel_identical': True, **stats, 'mask_diagnostics': diagnostics}
        records.append(record)
        if number % 20 == 0 or number == clip['frame_count']:
            print(f'{ident}: {number}/{clip["frame_count"]}, alpha identical, L error max {stats["lightness_abs_max"]:.3f}', flush=True)
    if draft_only:
        return None
    assert sha(sample/'蒙版配置.json') == config_sha and sha(Path(__file__).with_name('colour_material_masks.py')) == script_sha, 'Masks changed during export'
    for record in records:
        assert sha(base/f'frame_{record["frame"]:06d}.png') == record['source_rgba_sha256'], 'Base frame changed'
    runtime_clip = dict(clip, source_path=str((library/clip['original_path']).resolve()))
    webm = sample/'视频'/f'{ident}_校色.webm'
    alpha_check = make_alpha_webm(sample, runtime_clip, webm)
    comparison_video, preview_check = encode_comparison(sample, library, clip)
    notes = ['局部RGB校色样片，等待用户确认；未替换主素材库。',
             '保留每帧轮廓、透明度、尺寸、位置和明暗；每帧重新细化跟踪的局部蒙版。',
             '脸、眼睛、裸露指尖与金色装饰保护；不恢复生成结构差异。']
    if ident == 'LZ014':
        notes.append('原片蓝金裙含四视图没有的金色纹样；校色保留金纹与裙型，不能视为完全同款服装。')
    metadata = {'version': 1, 'operation': 'local_RGB_colour_pilot', 'clip_id': ident,
                'status': 'sample_pending_user_confirmation', 'completed_at': datetime.now(timezone.utc).isoformat(),
                'base_export_completed_at': base_meta['completed_at'], 'base_metadata_sha256': sha(base/'metadata.json'),
                'reference_sha256': sha(sample/'参考/原始四视图.png'), 'palette_sha256': sha(sample/'参考/色彩锚点.json'),
                'mask_config_sha256': config_sha, 'mask_code_sha256': script_sha,
                'mask_code_source_project_relative': 'tools/colour_material_masks.py',
                'mask_config_source': '蒙版配置.json',
                'frame_count': clip['frame_count'], 'transform': base_meta['transform'], 'comparison_fixed_crop_bbox': list(box),
                'method': 'Tracked hand-annotated material supports plus current-frame RGB/alpha refinement. CIELAB a/b correction; original L retained with gamut protection. No generative repainting.',
                'strengths': STRENGTH, 'alpha_pixel_identical_all_frames': True, 'notes': notes, 'frames': records,
                'applied_mask_labels': {'0': 'unchanged', **{str(i): name for i, name in enumerate(MATERIALS, 1)}},
                'alpha_video_validation': alpha_check, 'comparison_video_validation': preview_check,
                'review_status': 'full_frame_visual_review_pending'}
    write_json(output/'metadata.json', metadata)
    return {'id': ident, 'short_name': clip.get('short_name', ident), 'frame_count': clip['frame_count'],
            'duration_sec': clip['duration_sec'], 'frames': [{'frame': f['frame'], 'time_sec': f['time_sec']} for f in clip['frames']],
            'rgba_directory': output.relative_to(sample).as_posix(), 'alpha_video': webm.relative_to(sample).as_posix(),
            'comparison_video': comparison_video, 'notes': notes, 'review_status': metadata['review_status']}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--library', default='丽兹素材库')
    parser.add_argument('--sample-dir', default='校色样片/v1')
    parser.add_argument('--ids', nargs='+', default=['LZ001', 'LZ009', 'LZ014'])
    parser.add_argument('--draft-only', action='store_true')
    parser.add_argument('--no-index', action='store_true', help='Write per-clip records for later serial merge')
    args = parser.parse_args()
    cv2.setNumThreads(2)
    library = Path(args.library).resolve()
    sample = library/args.sample_dir
    manifest = json.loads((library/'索引/manifest.json').read_text(encoding='utf-8'))
    catalog = json.loads((library/'索引/assets.json').read_text(encoding='utf-8'))
    names = {a['id']: a['short_name'] for a in catalog['assets']}
    index_path = sample/'样片索引.json'
    existing = json.loads(index_path.read_text(encoding='utf-8')) if index_path.exists() else {}
    clips = {c['id']: c for c in existing.get('clips', [])}
    for clip in manifest['clips']:
        if clip['id'] not in args.ids:
            continue
        clip = dict(clip, short_name=names[clip['id']])
        record = process(library, sample, clip, args.draft_only)
        if record:
            clips[clip['id']] = record
            write_json(sample/'.cache'/'completed_clips'/f'{clip["id"]}.json', record)
            if not args.no_index:
                write_json(index_path, {'version': 1, 'status': 'sample_pending_user_confirmation',
                                        'reference': '参考/原始四视图.png', 'clips': sorted(clips.values(), key=lambda c: c['id'])})
    print('Draft images ready.' if args.draft_only else 'All requested sample clips exported.', flush=True)


if __name__ == '__main__':
    main()
