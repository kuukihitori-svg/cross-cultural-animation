"""Non-destructive full-library palette and fold exports, with per-clip recipes."""
from __future__ import annotations
import argparse
import hashlib
import json
import shutil
from datetime import datetime, timezone
from pathlib import Path
import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont
from colour_full_masks import iter_full_masks
from colour_full_palette import grade_frame_palette, CONFIRMED_V4_IDS, PROTECTION_THRESHOLDS
from colour_dark_leather import adapt_dark_leather
from grade_colour_samples import comparison, union_crop, encode_comparison, LABEL_COLOURS
from matte_characters import make_alpha_webm

ENGINE_NAMES = ('colour_full_masks.py', 'colour_full_palette.py',
                'colour_reference_palette.py', 'skirt_temporal_v3.py', 'skirt_fold_colour_v3.py')

def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()

def read(path):
    return json.loads(Path(path).read_text(encoding='utf-8-sig'))

def write(path, value):
    path = Path(path); path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')

def initialize(library):
    target = library/'统一校色/v1'
    (target/'材质标注').mkdir(parents=True, exist_ok=True)
    for name in ('原始四视图.png', '色彩锚点.json'):
        dest = target/'参考'/name
        dest.parent.mkdir(parents=True, exist_ok=True)
        if not dest.exists(): shutil.copy2(library/'校色样片/v4/参考'/name, dest)
    return target

def engine_snapshot(target, *, dark_leather_enabled=False):
    if not isinstance(dark_leather_enabled, bool):
        raise ValueError('Deep-leather snapshot flag must be boolean')
    names = ENGINE_NAMES + (('colour_dark_leather.py',) if dark_leather_enabled else ())
    sources = {name: Path(__file__).with_name(name) for name in names}
    hashes = {name: sha(path) for name, path in sources.items()}
    version = hashlib.sha256(json.dumps(hashes, sort_keys=True).encode()).hexdigest()[:16]
    folder = target/'算法快照'/version
    folder.mkdir(parents=True, exist_ok=True)
    for name, path in sources.items():
        dest = folder/name
        if not dest.exists(): shutil.copy2(path, dest)
        if sha(dest) != hashes[name]: raise ValueError('Algorithm snapshot changed')
    return {'id': version, 'files': [{'name': name, 'path': (folder/name).relative_to(target).as_posix(),
                                    'sha256': hashes[name]} for name in names]}, hashes

def view_pair(original, revised, crop, cid, n, pts):
    im = comparison(original, revised, crop, cid, n, pts)
    draw = ImageDraw.Draw(im); draw.rectangle((0,0,1023,39), fill=(248,249,252))
    font = ImageFont.truetype('C:/Windows/Fonts/msyh.ttc', 19)
    draw.text((15,8), '原始透明素材', font=font, fill=(48,39,63))
    draw.text((525,8), '四视图统一校色', font=font, fill=(48,39,63))
    draw.text((807,8), f'{cid} #{n:03d}', font=font, fill=(70,55,86))
    return im

def publish_mask(target, directory, cid, name, values, *, labels=False):
    p = target/directory/cid/name; p.parent.mkdir(parents=True, exist_ok=True)
    im = Image.fromarray(values)
    if labels:
        im = im.convert('P'); palette = [v for c in LABEL_COLOURS for v in c]
        im.putpalette(palette + [0]*(768-len(palette)))
        im.save(p, compress_level=9, transparency=0)
    else: im.save(p, compress_level=9)
    return sha(p)

def fixed_tone(library, target, cid, config, cache):
    recipe = read(config)['clips'][cid]
    count = read(library/'人物透明序列'/cid/'metadata.json')['frame_count']
    if 'tone_anchor_frames' in recipe:
        numbers = list(map(int,recipe['tone_anchor_frames']))
        if numbers != sorted(set(numbers)) or not numbers or any(not 1<=n<=count for n in numbers):
            raise ValueError(f'{cid}: invalid fixed tone anchor frames')
    else:
        # Adding dense skin/hand annotations must not accidentally alter the
        # cloth photometry anchors. One clip-wide tone range stays fixed.
        numbers = sorted({1,max(1,round(count/4)),max(1,round(count/2)),max(1,round(3*count/4)),count} |
            {int(n) for r in recipe['regions'].values() if r['material'] in ('skirt','skirt_inner') for n in r['keyframes']})
    values = []
    for row in iter_full_masks(library, cid, cache/'tone_masks', config_path=config, frame_numbers=numbers):
        n = row['frame']; x0,y0,x1,y1 = row['roi_xyxy']
        rgba = np.asarray(Image.open(library/'人物透明序列'/cid/f'frame_{n:06d}.png').convert('RGBA'))[y0:y1,x0:x1]
        selected = (row['skirt']>.85) & (rgba[...,3]>240)
        if selected.any():
            lab = cv2.cvtColor(rgba[...,:3].astype(np.float32)/255, cv2.COLOR_RGB2LAB)
            values.append(lab[...,0][selected])
    if not values: raise ValueError(f'{cid}: no confirmed opaque cloth in keyframes')
    lo,hi = map(float, np.percentile(np.concatenate(values), [3,97]))
    if hi-lo < 8: lo = max(0., hi-8.)
    return [lo,hi], numbers

def process(library, cid, *, frames=None, force=False, images_only=False):
    target = initialize(library)
    source = next(c for c in read(library/'索引/manifest.json')['clips'] if c['id']==cid)
    catalog = next(c for c in read(library/'索引/assets.json')['assets'] if c['id']==cid)
    src = library/'人物透明序列'/cid
    base = read(src/'metadata.json'); count = int(base['frame_count'])
    if count != source['frame_count']: raise ValueError('Source frame count mismatch')
    numbers = frames if frames is not None else list(range(1,count+1))
    if numbers != sorted(set(numbers)) or any(not 1<=n<=count for n in numbers): raise ValueError('Invalid frame subset')
    draft = frames is not None
    outroot = target/'.cache/drafts' if draft else target
    out = outroot/'人物透明序列'/cid; out.mkdir(parents=True, exist_ok=True)
    crop = union_crop(base)
    recipe = target/'材质标注'/f'{cid}.json'
    approved = cid in CONFIRMED_V4_IDS
    dark_leather_enabled = False if approved else read(recipe)['clips'][cid].get('dark_leather_reference', False)
    if not isinstance(dark_leather_enabled, bool):
        raise ValueError(f'{cid}: dark_leather_reference must be boolean')
    snapshot, hashes = engine_snapshot(target, dark_leather_enabled=dark_leather_enabled)
    meta_path = out/'metadata.json'
    config_sha = None if approved else sha(recipe)
    if not draft and not force and meta_path.exists():
        previous = read(meta_path)
        if (previous.get('status')=='export_complete_visual_review_pending' and
            previous.get('config_sha256')==config_sha and previous.get('source_metadata_sha256')==sha(src/'metadata.json') and
            previous.get('engine_snapshot',{}).get('id')==snapshot['id'] and len(previous.get('frames',[]))==count):
            if all(sha(out/f"frame_{r['frame']:06d}.png")==r['output_rgba_sha256'] for r in previous['frames']):
                print(cid,'existing complete export reused',flush=True); return
    cache = target/'.cache'/cid
    cache.mkdir(parents=True, exist_ok=True)
    tone, tone_frames = (None, []) if approved else fixed_tone(library,target,cid,recipe,cache)
    rows = ([{'frame': n} for n in numbers] if approved else
            iter_full_masks(library,cid,cache/'masks',config_path=recipe,frame_numbers=numbers,
                            progress=lambda msg:print(msg,flush=True)))
    records=[]
    approved_meta = library/'校色样片/v4/人物透明序列'/cid/'metadata.json'
    approved_rows = {r['frame']:r for r in read(approved_meta)['frames']} if approved else {}
    by_time = {r['frame']:r for r in source['frames']}
    for row in rows:
        n=row['frame']; name=f'frame_{n:06d}.png'; p=src/name
        original=np.asarray(Image.open(p).convert('RGBA')); result=original.copy()
        shape=original.shape[:2]
        if approved:
            approved_path=approved_meta.parent/name
            result=np.asarray(Image.open(approved_path).convert('RGBA')).copy()
            shutil.copy2(approved_path,out/name)
            mask_hashes={}
            for folder in ('裙子蒙版','上衣保护蒙版','非裙保护蒙版','应用蒙版'):
                dest=outroot/folder/cid/name;dest.parent.mkdir(parents=True,exist_ok=True)
                shutil.copy2(library/'校色样片/v4'/folder/cid/name,dest)
                mask_hashes[folder]=sha(dest)
            global_guard=None
            stats={'approved_v4_byte_identical':True,'approved_v4_rgba_sha256':sha(approved_path),
                   'approved_v4_frame_record':approved_rows[n]}
        else:
            x0,y0,x1,y1=row['roi_xyxy'];sl=np.s_[y0:y1,x0:x1]
            eligible=np.rint(row['skirt']*255).astype(np.uint8)
            inner=np.minimum(row['inner'],eligible.astype(np.float32)/255)
            materials=row['material_masks'];materials['skirt']=eligible.astype(np.float32)/255
            rgb,labels,stats=grade_frame_palette(original[sl][...,:3],original[sl][...,3],materials,
                skirt_eligible=eligible,skirt_inner=inner,skirt_tone_range=tone,
                skirt_protection=row['protected_nonskirt'])
            if dark_leather_enabled:
                rgb, boot_labels, leather_stats = adapt_dark_leather(
                    original[sl][...,:3], rgb, original[sl][...,3], materials)
                labels[boot_labels > 0] = boot_labels[boot_labels > 0]
                labels[~np.any(rgb != original[sl][...,:3], axis=-1)] = 0
                stats['dark_leather_reference'] = leather_stats
                stats['frozen_two_stage_changed_rgb_pixels'] = stats['changed_rgb_pixels']
                stats['changed_rgb_pixels'] = int(np.any(rgb != original[sl][...,:3], axis=-1).sum())
            result[sl][...,:3]=rgb
            full_labels=np.zeros(shape,np.uint8);full_labels[sl]=labels
            full_skirt=np.zeros(shape,np.uint8);full_skirt[sl]=eligible
            full_coat=np.zeros(shape,np.uint8);full_coat[sl]=row['protected_jacket']*255
            full_non=np.zeros(shape,np.uint8);full_non[sl]=row['protected_nonskirt']*255
            global_guard=np.zeros(shape,bool)
            for role,threshold in PROTECTION_THRESHOLDS.items():global_guard[sl] |= materials[role]>threshold
            full_global=global_guard.astype(np.uint8)*255
            assert np.array_equal(result[global_guard],original[global_guard])
            Image.fromarray(result).save(out/name,compress_level=9)
            mask_hashes={folder:publish_mask(outroot,folder,cid,name,arr,labels=folder=='应用蒙版')
                for folder,arr in [('裙子蒙版',full_skirt),('上衣保护蒙版',full_coat),
                                  ('非裙保护蒙版',full_non),('原色保护蒙版',full_global),('应用蒙版',full_labels)]}
            stats['mask_diagnostics']=row['diagnostic']
            stats['skirt_nonskirt_overlap_pixels']=int(((eligible>0)&(row['protected_nonskirt']>0)).sum())
            stats['global_protected_changed_pixels']=0
        assert result.shape==original.shape and np.array_equal(result[...,3],original[...,3])
        assert np.array_equal(result[original[...,3]==0],original[original[...,3]==0])
        view=view_pair(Image.fromarray(original),Image.fromarray(result),crop,cid,n,by_time[n]['time_sec'])
        compare_dir=outroot/'.cache/comparison'/cid;compare_dir.mkdir(parents=True,exist_ok=True)
        view.save(compare_dir/name.replace('.png','.jpg'),quality=86,subsampling=0)
        if draft or n in {1,max(1,count//4),max(1,count//2),max(1,3*count//4),count}:
            preview=outroot/'预览'/cid;preview.mkdir(parents=True,exist_ok=True)
            view.save(preview/name.replace('.png','.jpg'),quality=88,subsampling=0)
        records.append({'frame':n,'time_sec':by_time[n]['time_sec'],'source_rgba_sha256':sha(p),
            'output_rgba_sha256':sha(out/name),'alpha_sha256':hashlib.sha256(original[...,3].tobytes()).hexdigest(),
            'alpha_pixel_identical':True,'transparent_rgb_identical':True,
            'changed_rgb_pixels':int(np.any(result[...,:3]!=original[...,:3],axis=-1).sum()),
            'masks_sha256':mask_hashes,'diagnostics':stats})
        if n%30==0 or n==numbers[-1]:print(f'{cid}: {n}/{count} graded frames exported',flush=True)
    if not approved and sha(recipe)!=config_sha:raise RuntimeError('Recipe changed during export')
    assert all(sha(Path(__file__).with_name(k))==v for k,v in hashes.items()),'Pixel engine changed during export'
    meta={'version':1,'clip_id':cid,'frame_count':len(records),'source_frame_count':count,
        'status':'draft_keyframes_only' if draft else 'images_exported_video_pending',
        'generated_at':datetime.now(timezone.utc).isoformat(),'source_metadata_sha256':sha(src/'metadata.json'),
        'source_video_sha256':source['sha256'],'transform':base['transform'],'fixed_crop_bbox':list(crop),
        'engine_snapshot':snapshot,'config_path':None if approved else recipe.relative_to(target).as_posix(),
        'config_sha256':config_sha,'reference_sha256':sha(target/'参考/原始四视图.png'),
        'palette_sha256':sha(target/'参考/色彩锚点.json'),'tone_source_L_range':tone,'tone_anchor_frames':tone_frames,
        'dark_leather_reference':dark_leather_enabled,
        'generation':'reuse_user_confirmed_v4' if approved else 'explicit_material_palette_and_white_fold_grade',
        'approved_v4_metadata_path':approved_meta.relative_to(library).as_posix() if approved else None,
        'approved_v4_metadata_sha256':sha(approved_meta) if approved else None,
        'alpha_pixel_identical_all_frames':True,'transparent_rgb_identical_all_frames':True,
        'frames':records,'review_status':'full_frame_visual_review_required',
        'manual_review_path':f'审阅/人工复核/{cid}.json'}
    if not draft and not images_only:
        runtime=dict(source,source_path=str((library/source['original_path']).resolve()))
        webm=target/'视频'/f'{cid}_校色.webm'
        if approved:
            webm.parent.mkdir(parents=True,exist_ok=True)
            shutil.copy2(library/'校色样片/v4/视频'/f'{cid}_校色.webm',webm)
            alpha_check=read(approved_meta)['alpha_video_validation']
        else:alpha_check=make_alpha_webm(target,runtime,webm)
        mp4,compare_check=encode_comparison(target,library,source)
        meta.update(status='export_complete_visual_review_pending',alpha_video=webm.relative_to(target).as_posix(),
                    comparison_video=mp4,alpha_video_validation=alpha_check,comparison_video_validation=compare_check)
    write(meta_path,meta)
    if not draft:
        write(target/'.cache/completed_clips'/f'{cid}.json',{'id':cid,'short_name':catalog['short_name'],
            'frame_count':count,'duration_sec':source['duration_sec'],'rgba_directory':f'人物透明序列/{cid}',
            'metadata':f'人物透明序列/{cid}/metadata.json','metadata_sha256':sha(meta_path),
            'alpha_video':meta.get('alpha_video'),'comparison_video':meta.get('comparison_video'),
            'frames':[{'frame':r['frame'],'time_sec':r['time_sec']} for r in records],
            'generation':meta['generation'],'review_status':meta['review_status'],'manual_review':meta['manual_review_path']})
    print(cid,meta['status'],flush=True)

def finalize_videos(library, cid):
    """Encode existing verified full-frame exports without repeating RGB work.

    This updates only video fields and the metadata binding. Existing image
    review evidence must retain its page/frame hashes when rebinding to it.
    """
    target = initialize(library)
    source = next(c for c in read(library/'索引/manifest.json')['clips'] if c['id']==cid)
    out = target/'人物透明序列'/cid
    path = out/'metadata.json'
    meta = read(path)
    count = int(source['frame_count'])
    if (meta.get('frame_count') != count or
            [r['frame'] for r in meta['frames']] != list(range(1,count+1))):
        raise ValueError(f'{cid}: full ordered PNG export is required')
    if meta['source_metadata_sha256'] != sha(library/'人物透明序列'/cid/'metadata.json'):
        raise ValueError(f'{cid}: source metadata changed')
    if meta.get('config_path') and meta['config_sha256'] != sha(target/meta['config_path']):
        raise ValueError(f'{cid}: material recipe changed after PNG export')
    for item in meta['engine_snapshot']['files']:
        if sha(target/item['path']) != item['sha256']:
            raise ValueError(f'{cid}: immutable pixel snapshot changed')
    for row in meta['frames']:
        name=f"frame_{row['frame']:06d}.png"
        if sha(out/name) != row['output_rgba_sha256']:
            raise ValueError(f'{cid} #{row["frame"]}: exported PNG changed')
        if sha(library/'人物透明序列'/cid/name) != row['source_rgba_sha256']:
            raise ValueError(f'{cid} #{row["frame"]}: original PNG changed')
        for folder, expected in row['masks_sha256'].items():
            if sha(target/folder/cid/name) != expected:
                raise ValueError(f'{cid} #{row["frame"]}: exported mask changed')
        if not (target/'.cache/comparison'/cid/name.replace('.png','.jpg')).is_file():
            raise ValueError(f'{cid} #{row["frame"]}: comparison cache is missing')
    before_metadata_sha=sha(path)
    runtime=dict(source,source_path=str((library/source['original_path']).resolve()))
    webm=target/'视频'/f'{cid}_校色.webm'
    if cid in CONFIRMED_V4_IDS:
        webm.parent.mkdir(parents=True,exist_ok=True)
        shutil.copy2(library/'校色样片/v4/视频'/webm.name,webm)
        alpha_check=read(library/'校色样片/v4/人物透明序列'/cid/'metadata.json')['alpha_video_validation']
    else:
        alpha_check=make_alpha_webm(target,runtime,webm)
    mp4, compare_check=encode_comparison(target,library,source)
    if sha(path) != before_metadata_sha:
        raise RuntimeError(f'{cid}: metadata changed during video encoding')
    meta.update(status='export_complete_visual_review_pending',
                alpha_video=webm.relative_to(target).as_posix(),comparison_video=mp4,
                alpha_video_validation=alpha_check,comparison_video_validation=compare_check)
    write(path,meta)
    completed=target/'.cache/completed_clips'/f'{cid}.json'
    record=read(completed)
    record.update(metadata_sha256=sha(path),alpha_video=meta['alpha_video'],comparison_video=mp4)
    write(completed,record)
    write(target/'.cache/video_finalization'/f'{cid}.json',{
        'before_metadata_sha256':before_metadata_sha,'after_metadata_sha256':sha(path),
        'rgba_and_masks_reused_byte_identical':True,'frame_count':count,
        'review_evidence_requires_explicit_metadata_rebinding':True})
    print(cid,'videos finalized from unchanged full-frame PNG and mask bytes',flush=True)


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--library',type=Path,default=Path('丽兹素材库'))
    ap.add_argument('--ids',nargs='+',required=True)
    ap.add_argument('--frames',nargs='+',type=int,help='Cache-only selected-frame draft')
    ap.add_argument('--force',action='store_true')
    ap.add_argument('--images-only',action='store_true')
    ap.add_argument('--videos-only',action='store_true',help='Finalize existing full PNG exports without changing image or mask bytes')
    args=ap.parse_args();cv2.setNumThreads(2);library=args.library.resolve()
    known={c['id'] for c in read(library/'索引/manifest.json')['clips']}
    if len(set(args.ids))!=len(args.ids) or not set(args.ids)<=known:raise ValueError('Unknown/duplicate clip IDs')
    if args.videos_only and (args.images_only or args.frames or args.force):
        raise ValueError('--videos-only cannot be combined with draft/force/images-only')
    if args.videos_only:
        for cid in args.ids:finalize_videos(library,cid)
        return
    for cid in args.ids:process(library,cid,frames=args.frames,force=args.force,images_only=args.images_only)

if __name__=='__main__':main()
