#!/usr/bin/env python3
"""Rebuild ignored source-frame PNGs from the preserved local videos.

Does not alter source names, review notes, timing, or the saved manifest.
"""
import argparse
import hashlib
import json
from pathlib import Path
import av


def restore(root, ids):
    manifest = json.loads((root/'索引'/'manifest.json').read_text(encoding='utf-8-sig'))
    for clip in manifest['clips']:
        cid = clip['id']
        if ids and cid not in ids:
            continue
        original = root/clip['original_path']
        with original.open('rb') as stream:
            actual_hash = hashlib.file_digest(stream, 'sha256').hexdigest()
        if actual_hash != clip['sha256']:
            raise ValueError(f'{cid}: preserved video SHA256 mismatch')
        directory = root/'.cache'/'frames'/cid
        directory.mkdir(parents=True, exist_ok=True)
        with av.open(str(original)) as container:
            stream = container.streams[clip['video_stream_index']]
            count = 0
            for count, frame in enumerate(container.decode(stream), 1):
                if count > clip['frame_count']:
                    raise ValueError(f'{cid}: more decoded frames than manifest')
                expected = clip['frames'][count-1]
                if abs(float(frame.pts*frame.time_base)-expected['pts_seconds']) > .000001:
                    raise ValueError(f'{cid} frame {count}: source PTS mismatch')
                path = directory/f'frame_{count:06d}.png'
                if not path.exists():
                    frame.to_image().save(path, compress_level=3)
            if count != clip['frame_count']:
                raise ValueError(f'{cid}: decoded frame count mismatch')
        print(f'{cid}: {count} source frames available', flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--out', default='丽兹素材库')
    parser.add_argument('--ids', nargs='*')
    args = parser.parse_args()
    restore(Path(args.out).resolve(), set(args.ids) if args.ids else None)
