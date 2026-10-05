#!/usr/bin/env python3
"""Read-only checks of source coverage, audio and every delivered RGBA frame."""
from __future__ import annotations
import argparse
import hashlib
import json
from pathlib import Path
from datetime import datetime, timezone
import av
import numpy as np
from PIL import Image

def digest(path):
    h = hashlib.sha256()
    with path.open('rb') as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b''):
            h.update(block)
    return h.hexdigest()

def audio_audit(root, clips):
    result = []
    for clip in clips:
        samples, squares, peak = 0, 0.0, 0.0
        with av.open(str(root / clip['original_path'])) as container:
            for stream in container.streams.audio:
                for frame in container.decode(stream):
                    raw = frame.to_ndarray()
                    values = raw.astype(np.float64)
                    if np.issubdtype(raw.dtype, np.integer):
                        if raw.dtype == np.uint8:
                            values = (values - 128) / 128
                        else:
                            values /= max(abs(np.iinfo(raw.dtype).min), np.iinfo(raw.dtype).max)
                    samples += values.size
                    squares += float(np.square(values).sum())
                    peak = max(peak, float(np.abs(values).max(initial=0)))
        rms = (squares / samples) ** .5 if samples else 0
        item = {'id': clip['id'], 'decoded_samples': samples,
                'peak_normalized': peak, 'rms_normalized': rms,
                'rms_dbfs': float(20 * np.log10(rms)) if rms else None,
                'status': 'digital_silence' if peak == 0 and samples else 'signal_present' if peak else 'no_decoded_audio',
                'listened': False}
        result.append(item)
        print(f"{clip['id']} audio {item['status']} peak={peak:.6f}", flush=True)
    target = root / '索引' / 'audio_audit.json'
    target.write_text(json.dumps({'clips': result}, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')
    return result

def full_audit(root, clips, partial):
    notes, transparent_reviews = {}, {}
    errors, records = [], []
    common_canvas = None
    for path in sorted((root / '索引').glob('notes_LZ*.json')):
        for item in json.loads(path.read_text(encoding='utf-8-sig')):
            if item['id'] in notes:
                errors.append(f"duplicate review {item['id']}")
            notes[item['id']] = item
    for path in sorted((root / '索引').glob('transparent_review_LZ*.json')):
        for item in json.loads(path.read_text(encoding='utf-8-sig')):
            if item['id'] in transparent_reviews:
                errors.append(f"duplicate transparent review {item['id']}")
            transparent_reviews[item['id']] = item
    for clip in clips:
        cid = clip['id']
        issues = []
        note = notes.get(cid)
        source_ok = digest(root / clip['original_path']) == clip['sha256']
        if not source_ok:
            issues.append('original_hash_mismatch')
        if not note or note.get('reviewed_frame_count') != clip['frame_count'] or note.get('reviewed_pages') != clip['review']['all_frame_pages']:
            issues.append('source_review_coverage_mismatch')
        metadata_path = root / '人物透明序列' / cid / 'metadata.json'
        if not metadata_path.exists():
            if not partial:
                issues.append('transparent_metadata_missing')
            records.append({'id': cid, 'status': 'pending', 'issues': issues})
            errors.extend(f'{cid}: {i}' for i in issues)
            continue
        metadata = json.loads(metadata_path.read_text(encoding='utf-8-sig'))
        if partial and (metadata['status'] != 'complete' or metadata.get('version', 0) < 4):
            records.append({'id': cid, 'status': 'pending', 'issues': issues})
            errors.extend(f'{cid}: {i}' for i in issues)
            continue
        if metadata['status'] != 'complete' or metadata['frame_count'] != clip['frame_count'] or metadata['source_sha256'] != clip['sha256']:
            issues.append('transparent_metadata_mismatch')
        transform = metadata.get('transform', {})
        canvas = tuple(transform.get('canvas_size', (0, 0)))
        if common_canvas is None:
            common_canvas = canvas
        if canvas != common_canvas:
            issues.append('common_canvas_mismatch')
        if metadata.get('version', 0) < 4 or metadata.get('background_refinement_version') != 1:
            issues.append('final_export_version_mismatch')
        if abs(transform.get('actual_reference_height_pixels', 0)-840) > .01 or transform.get('scale_reduced_to_fit'):
            issues.append('uniform_character_height_mismatch')
        if abs(transform.get('bottom_baseline',0)-(canvas[1]-44)) > .01:
            issues.append('common_baseline_mismatch')
        review = transparent_reviews.get(cid, {})
        review_stamp = root / '审阅' / '透明全帧' / cid / 'review_manifest.json'
        stamp = json.loads(review_stamp.read_text(encoding='utf-8-sig')) if review_stamp.exists() else {}
        manual_ok = (review.get('reviewed_frame_count') == clip['frame_count']
                     and review.get('export_version') == metadata.get('version')
                     and review.get('export_completed_at') == metadata.get('completed_at')
                     and review.get('reference_frame') == transform.get('reference_frame')
                     and review.get('reviewed_pages') == stamp.get('pages')
                     and stamp.get('fingerprint', {}).get('completed_at') == metadata.get('completed_at')
                     and stamp.get('fingerprint', {}).get('transform') == transform
                     and stamp.get('fingerprint', {}).get('layout_version') == 4
                     and review.get('status') in ('通过', '有限可用'))
        if not partial and not manual_ok:
            issues.append('manual_transparent_review_missing_or_stale')
        bounds, alpha_min, alpha_max, empty, border = [], 255, 0, [], []
        frame_directory = metadata_path.parent
        pngs = list(frame_directory.glob('frame_*.png'))
        if len(pngs) != clip['frame_count']:
            issues.append('transparent_count_mismatch')
        for source_frame in clip['frames']:
            number = source_frame['frame']
            path = frame_directory / f'frame_{number:06d}.png'
            if not path.exists():
                issues.append(f'frame_missing_{number}')
                continue
            with Image.open(path) as im:
                if im.mode != 'RGBA' or im.size != canvas:
                    issues.append(f'frame_format_{number}')
                    continue
                alpha = np.asarray(im.getchannel('A'))
                alpha_min = min(alpha_min, int(alpha.min()))
                alpha_max = max(alpha_max, int(alpha.max()))
                y, x = np.where(alpha >= 32)
                if not len(x):
                    empty.append(number)
                else:
                    box = [int(x.min()), int(y.min()), int(x.max())+1, int(y.max())+1]
                    bounds.append(box)
                    if box[0] <= 2 or box[1] <= 2 or box[2] >= canvas[0]-2 or box[3] >= canvas[1]-2:
                        border.append(number)
        if empty:
            issues.append('empty_alpha')
        if alpha_min != 0 or alpha_max < 250:
            issues.append('alpha_range_invalid')
        if border:
            issues.append('normalized_output_border_touch')
        if bounds:
            boxes = np.asarray(bounds)
            union = [int(boxes[:,0].min()),int(boxes[:,1].min()),int(boxes[:,2].max()),int(boxes[:,3].max())]
        else:
            union = None
        records.append({'id': cid, 'status': 'pass' if not issues else 'fail', 'issues': issues,
                        'original_sha256_verified': source_ok, 'reviewed_source_frames': note.get('reviewed_frame_count') if note else 0,
                        'rgba_count': len(pngs), 'rgba_alpha_range': [alpha_min, alpha_max], 'normalized_union_bbox': union,
                        'canvas_size': canvas, 'reference_height_px': transform.get('actual_reference_height_pixels'),
                        'empty_frames': empty, 'output_border_frames': border,
                        'source_crop_frames': [f['frame'] for f in metadata['frames'] if f.get('source_edge_touch')],
                        'mask_anomaly_frames': [f['frame'] for f in metadata['frames'] if f.get('flags')],
                        'manual_transparent_qa': review.get('status') if manual_ok else 'pending_or_stale'})
        errors.extend(f'{cid}: {i}' for i in issues)
        print(f'{cid} {records[-1]["status"]} ({len(pngs)} RGBA frames)', flush=True)
    result = {'created_at': datetime.now(timezone.utc).isoformat(), 'partial': partial,
              'total_clips': len(clips), 'total_source_frames': sum(c['frame_count'] for c in clips),
              'all_source_reviewed': len(notes)==len(clips) and all(notes.get(c['id'],{}).get('reviewed_frame_count')==c['frame_count'] for c in clips),
              'all_transparent_reviewed': all(r.get('manual_transparent_qa') in ('通过', '有限可用') for r in records),
              'common_canvas_size': common_canvas, 'reference_height_px': 840,
              'completed_clips': sum(r['status']!='pending' for r in records), 'errors': errors, 'clips': records,
              'status': 'pass' if not errors and all(r['status']=='pass' for r in records) else 'partial' if partial and not errors else 'fail'}
    (root / '索引' / 'qa_report.json').write_text(json.dumps(result, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')
    return result

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--out', default='丽兹素材库')
    parser.add_argument('--audio-only', action='store_true')
    parser.add_argument('--partial', action='store_true')
    args = parser.parse_args()
    root = Path(args.out).resolve()
    clips = json.loads((root / '索引' / 'manifest.json').read_text(encoding='utf-8-sig'))['clips']
    if args.audio_only:
        audio_audit(root, clips)
    else:
        result = full_audit(root, clips, args.partial)
        if result['errors']:
            raise SystemExit('\n'.join(result['errors']))

if __name__ == '__main__':
    main()
