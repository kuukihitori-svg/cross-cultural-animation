"""Propose ignored source masks from explicit, inspected-source point prompts.

Run in the isolated SAM environment. No delivery recipe, pixel or review state
is changed. Prediction scores never count as inspection or approval.
"""
from pathlib import Path
import argparse
import hashlib
import json
import time
import numpy as np
from PIL import Image, ImageDraw
import torch
from sam2.build_sam import build_sam2
from sam2.sam2_image_predictor import SAM2ImagePredictor


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--library', type=Path, default=Path('丽兹素材库'))
    ap.add_argument('--specs', type=Path, required=True)
    args = ap.parse_args()
    lib = args.library.resolve()
    root = lib / '.cache/sam2-local'
    specs = json.loads(args.specs.read_text(encoding='utf-8'))
    torch.set_num_threads(2)
    started = time.monotonic()
    with torch.inference_mode(), torch.autocast('cuda', dtype=torch.bfloat16):
        model = build_sam2('configs/sam2.1/sam2.1_hiera_t.yaml',
                          str(root / 'sam2.1_hiera_tiny.pt'),
                          device='cuda', apply_postprocessing=False)
        predictor = SAM2ImagePredictor(model)
        for clip in specs['clips']:
            cid = clip['clip_id']
            out = root / 'prompts' / cid / f'image_{sha(args.specs)[:12]}'
            out.mkdir(parents=True, exist_ok=True)
            objects = {}
            for spec in clip['seeds']:
                n = int(spec['frame'])
                source = lib / f'.cache/frames/{cid}/frame_{n:06d}.png'
                rgb = np.array(Image.open(source).convert('RGB'))
                box = np.array(spec['box'], dtype=np.float32)
                pad = int(spec.get('crop_pad', 24))
                b = [max(0, int(box[0])-pad), max(0, int(box[1])-pad),
                     min(rgb.shape[1], int(box[2])+pad),
                     min(rgb.shape[0], int(box[3])+pad)]
                if b[2] <= b[0] or b[3] <= b[1]:
                    raise ValueError('Empty source crop')
                crop = rgb[b[1]:b[3], b[0]:b[2]]
                points = np.array(spec['positive'] + spec['negative'], np.float32)
                labels = np.array([1]*len(spec['positive']) + [0]*len(spec['negative']))
                predictor.set_image(crop)
                masks, scores, _ = predictor.predict(
                    point_coords=points-np.array(b[:2]), point_labels=labels,
                    box=box-np.array(b[:2]+b[:2]), multimask_output=False)
                mask = np.zeros(rgb.shape[:2], np.uint8)
                mask[b[1]:b[3], b[0]:b[2]] = masks[0].astype(np.uint8)*255
                name = spec['region']
                mp = out / f'{n:06d}_{name}.png'
                Image.fromarray(mask).save(mp)
                key = int(spec['object_id'])
                obj = objects.setdefault(key, dict(object_id=key, region=name,
                                                   material=spec['material'], prompts=[]))
                obj['prompts'].append(dict(frame=n, mask_path=str(mp), sha256=sha(mp),
                                          source_sha256=sha(source), prediction_score=float(scores[0]),
                                          actual_source_spec=spec, source_crop=b))
                overlay = crop.copy()
                eligible = mask[b[1]:b[3], b[0]:b[2]] > 0
                overlay[eligible] = (overlay[eligible]*.55 + np.array([20,230,130])*.45).astype(np.uint8)
                scale = 3
                w, h = crop.shape[1]*scale, crop.shape[0]*scale
                pair = Image.new('RGB', (w*2+12, h+24), 'white')
                pair.paste(Image.fromarray(crop).resize((w,h), Image.Resampling.NEAREST), (0,24))
                pair.paste(Image.fromarray(overlay).resize((w,h), Image.Resampling.NEAREST), (w+12,24))
                ImageDraw.Draw(pair).text((3,3), f'{cid} source {n} {name} / candidate only', fill='black')
                pair.save(out / f'{n:06d}_{name}_inspect.png')
            manifest = dict(clip_id=cid, status='source_image_candidates_pending_actual_inspection',
                            objects=list(objects.values()), model=json.loads((root/'provenance.json').read_text()),
                            tool_sha256=sha(__file__), explicit_specs_sha256=sha(args.specs),
                            elapsed_seconds=round(time.monotonic()-started,3))
            (out/'prompts.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
            print(cid, 'candidate seeds', out.relative_to(lib), flush=True)


if __name__ == '__main__':
    main()
