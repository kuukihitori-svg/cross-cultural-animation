#!/usr/bin/env python3
"""Record endpoint placement for already visually reviewed video transitions."""
import argparse
import json
from pathlib import Path
import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageOps


def endpoint(root, cid, frame):
    metadata = json.loads((root/'人物透明序列'/cid/'metadata.json').read_text(encoding='utf-8-sig'))
    if metadata.get('status') != 'complete' or metadata.get('version', 0) < 4:
        raise ValueError(f'{cid}: final export pending')
    image = Image.open(root/'人物透明序列'/cid/f'frame_{frame:06d}.png').convert('RGBA')
    alpha = np.asarray(image.getchannel('A'))
    y, x = np.where(alpha >= 128)
    if not len(x):
        raise ValueError(f'{cid} frame {frame}: empty foreground')
    bottom = int(y.max())
    feet = x[y >= bottom - 24]
    anchor = [float(np.median(feet)), float(bottom+1)]
    bbox = [int(x.min()), int(y.min()), int(x.max()+1), bottom+1]
    return metadata, image, anchor, bbox


def build(root):
    path = root/'索引'/'transitions.json'
    data = json.loads(path.read_text(encoding='utf-8-sig'))
    directory = root/'审阅'/'衔接'/'透明端点'
    directory.mkdir(parents=True, exist_ok=True)
    font = ImageFont.truetype('C:/Windows/Fonts/arial.ttf', 18)
    for item in data['transitions'] + data['loops']:
        source, target = item['source'], item['target']
        source_frame, target_frame = item['source_frame'], item['target_frame']
        sm, si, sa, sb = endpoint(root, source, source_frame)
        tm, ti, ta, tb = endpoint(root, target, target_frame)
        if sm['transform']['canvas_size'] != tm['transform']['canvas_size']:
            raise ValueError('Inconsistent common canvas')
        delta = [round(sa[i]-ta[i], 3) for i in range(2)]
        union = tm['transform']['union_bbox']
        scale = tm['transform']['scale']
        translation = tm['transform']['translation']
        shifted_union = [union[0]*scale+translation[0]+delta[0], union[1]*scale+translation[1]+delta[1],
                         union[2]*scale+translation[0]+delta[0], union[3]*scale+translation[1]+delta[1]]
        width, height = ti.size
        outside = (shifted_union[0] < 0 or shifted_union[1] < 0 or shifted_union[2] > width or shifted_union[3] > height)
        aligned = ti.transform(ti.size, Image.Transform.AFFINE,
                               (1, 0, -delta[0], 0, 1, -delta[1]), Image.Resampling.BICUBIC)
        sheet = Image.new('RGB', (1016, 450), (237, 241, 246))
        draw = ImageDraw.Draw(sheet)
        draw.text((16, 12), f'{source} #{source_frame:06d} -> {target} #{target_frame:06d}', font=font, fill=(24, 30, 40))
        draw.text((16, 38), f'Target placement delta: x {delta[0]:+.1f} / y {delta[1]:+.1f} px; height 840 px', font=font, fill=(24, 30, 40))
        for index, (im, label) in enumerate(((si, 'SOURCE END'), (ti, 'TARGET START'), (aligned, 'TARGET PLACED AT SOURCE FEET'))):
            tile = Image.new('RGBA', (320, 320), (30, 34, 42, 255))
            thumbnail = ImageOps.contain(im, (320, 320), Image.Resampling.LANCZOS)
            tile.alpha_composite(thumbnail, ((320-thumbnail.width)//2, (320-thumbnail.height)//2))
            x = 16 + index*332
            sheet.paste(tile.convert('RGB'), (x, 82))
            draw.text((x, 412), label, font=font, fill=(24, 30, 40))
        output = directory/f'{source}_{source_frame:06d}__{target}_{target_frame:06d}.jpg'
        sheet.save(output, quality=92, subsampling=0)
        item['normalized_alignment'] = {
            'canvas_size': list(si.size), 'character_reference_height_px': 840,
            'source_export_completed_at': sm['completed_at'], 'target_export_completed_at': tm['completed_at'],
            'source_anchor': sa, 'target_anchor': ta, 'target_translation_delta_px': delta,
            'source_endpoint_bbox': sb, 'target_endpoint_bbox': tb,
            'anchor_method': 'median x in lowest 25 opaque foreground rows; bottom y',
            'placement_note': 'Translate the whole target clip by this delta; do not rescale individual frames. This aligns feet, not pose or velocity.',
            'target_motion_union_outside_canvas_after_translation': outside,
            'comparison_path': output.relative_to(root).as_posix(),
        }
        print(f'{source} -> {target}: offset {delta}', flush=True)
    data['normalized_alignment_note'] = 'Numbers refer to final RGBA exports. Source-pose ratings alone do not guarantee a seamless joined animation; check facing, hands, velocity and the full shifted motion extent.'
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--out', default='丽兹素材库')
    args = parser.parse_args()
    build(Path(args.out).resolve())
