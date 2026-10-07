"""Independent pixel, provenance, timing and human-review audit of full exports."""
from __future__ import annotations
import argparse
from datetime import datetime, timezone
from pathlib import Path
import hashlib
import subprocess
import av
import cv2
import imageio_ffmpeg
import numpy as np
from PIL import Image
from build_colour_library import read, write, sha

VIEWS=('whole','head','upper','lower')
MASKS=('裙子蒙版','上衣保护蒙版','非裙保护蒙版','应用蒙版')


def need(ok, message):
    if not ok: raise ValueError(message)


def load_rgba(path):
    with Image.open(path) as im:
        need(im.mode=='RGBA',f'{path}: RGBA required')
        return np.asarray(im).copy()


def timing(path, source, tolerance):
    with av.open(str(path)) as container:
        rows=[float(f.pts*f.time_base) for f in container.decode(video=0)]
    expected=[r['time_sec'] for r in source['frames']]
    need(len(rows)==len(expected),f'{path}: decoded video frame count differs')
    error=max(abs(a-b) for a,b in zip(rows,expected))
    need(error<=tolerance,f'{path}: source PTS error {error}')
    return {'decoded_frame_count':len(rows),'max_source_pts_error_sec':error}


def alpha_video(path, rgba_path):
    rgba=load_rgba(rgba_path);h,w=rgba.shape[:2]
    args=[imageio_ffmpeg.get_ffmpeg_exe(),'-v','error','-c:v','libvpx-vp9','-i',str(path),
          '-frames:v','1','-pix_fmt','rgba','-f','rawvideo','-']
    proc=subprocess.run(args,capture_output=True,check=True)
    need(len(proc.stdout)==h*w*4,f'{path}: invalid decoded alpha sample')
    decoded=np.frombuffer(proc.stdout,np.uint8).reshape(h,w,4)[...,3]
    outside=rgba[...,3]==0;inside=rgba[...,3]>250
    a=float(np.median(decoded[outside]));b=float(np.median(decoded[inside]))
    need(a==0 and b>=250,f'{path}: alpha layer absent or invalid')
    return {'decoder':'ffmpeg libvpx-vp9','transparent_exterior_median':a,'opaque_interior_median':b}


def review(target, cid, meta_path, m):
    p=target/'审阅/全帧'/cid/'manifest.json';r=read(p);count=m['source_frame_count']
    need(r['sample_metadata_sha256']==sha(meta_path),f'{cid}: review metadata is stale')
    need([f['frame'] for f in r['frames']]==list(range(1,count+1)),f'{cid}: incomplete review frames')
    for view in VIEWS:
        coverage=[]
        for row in [q for q in r['pages'] if q['view']==view]:
            need(sha(target/row['path'])==row['sha256'],f'{cid}: changed review page')
            coverage.extend(range(row['start_frame'],row['end_frame']+1))
        need(coverage==list(range(1,count+1)),f'{cid}: incomplete {view} review coverage')
    for a,b in zip(r['frames'],m['frames']):
        for key in ('source_rgba_sha256','output_rgba_sha256','masks_sha256'):
            need(a[key]==b[key],f'{cid}: review frame binding differs')
    human_path=target/m['manual_review_path'];human=read(human_path)
    need(human['status']=='passed',f'{cid}: human review is not passed')
    need(human['metadata_sha256']==sha(meta_path) and human['review_manifest_sha256']==sha(p),f'{cid}: human proof is stale')
    need(human['reviewed_frames']==list(range(1,count+1)),f'{cid}: human proof does not cover every frame')
    need(not human.get('unresolved_issues',[]),f'{cid}: unresolved issues')
    if m['generation']=='reuse_user_confirmed_v4':
        need(human.get('evidence_type')=='approved_v4_review_reused',f'{cid}: missing approved pilot provenance')
        library=target.parent.parent
        for binding in human['prior_evidence']:
            need(sha(library/binding['path'])==binding['sha256'],f'{cid}: prior pilot evidence changed')
        need(human.get('user_approval_scope')=='2026-10-07 用户确认 v4 并要求推广至全库',f'{cid}: pilot confirmation missing')
    else:
        seen={(p['path'],p['sha256']) for p in human['viewed_pages']}
        need(seen=={(p['path'],p['sha256']) for p in r['pages']},f'{cid}: not every current review page was viewed')
    return {'manual_review_path':m['manual_review_path'],'manual_review_sha256':sha(human_path),
            'review_manifest_path':p.relative_to(target).as_posix(),'review_manifest_sha256':sha(p),
            'reviewed_frame_count':count,'review_page_count':len(r['pages']),'evidence_type':human.get('evidence_type','current_full_frame_visual_review')}


def audit_clip(library, cid, require_review=True):
    target=library/'统一校色/v1';src=library/'人物透明序列'/cid
    mp=target/'人物透明序列'/cid/'metadata.json';m=read(mp);base=read(src/'metadata.json')
    source=next(c for c in read(library/'索引/manifest.json')['clips'] if c['id']==cid)
    count=source['frame_count'];approved=m['generation']=='reuse_user_confirmed_v4'
    need(m['status']=='export_complete_visual_review_pending',f'{cid}: export is incomplete')
    need(m['frame_count']==count and m['source_frame_count']==count and [r['frame'] for r in m['frames']]==list(range(1,count+1)),f'{cid}: ordered complete source frames required')
    need(m['transform']==base['transform'],f'{cid}: original fixed transform changed')
    need(sha(src/'metadata.json')==m['source_metadata_sha256'],f'{cid}: source metadata changed')
    need(sha(library/source['original_path'])==m['source_video_sha256']==source['sha256'],f'{cid}: source video changed')
    need(sha(target/'参考/原始四视图.png')==m['reference_sha256'] and sha(target/'参考/色彩锚点.json')==m['palette_sha256'],f'{cid}: reference changed')
    for engine in m['engine_snapshot']['files']:
        need(sha(target/engine['path'])==engine['sha256'],f'{cid}: frozen pixel algorithm changed')
    if not approved:
        need(sha(target/m['config_path'])==m['config_sha256'],f'{cid}: source annotations changed')
        cfg=read(target/m['config_path'])
        need(cfg['clips'][cid]['source_metadata_sha256']==m['source_metadata_sha256'],f'{cid}: annotation source binding differs')
    else:
        need(sha(library/m['approved_v4_metadata_path'])==m['approved_v4_metadata_sha256'],f'{cid}: approved v4 metadata changed')
    changed=protected=gold=0
    for rec in m['frames']:
        n=rec['frame'];name=f'frame_{n:06d}.png';sp=src/name;rp=mp.parent/name
        need(sha(sp)==rec['source_rgba_sha256'] and sha(rp)==rec['output_rgba_sha256'],f'{cid} #{n}: image hash differs')
        old,new=load_rgba(sp),load_rgba(rp)
        need(old.shape==new.shape and tuple(old.shape[1::-1])==tuple(base['transform']['canvas_size']),f'{cid} #{n}: canvas changed')
        need(np.array_equal(old[...,3],new[...,3]),f'{cid} #{n}: alpha changed')
        need(hashlib.sha256(old[...,3].tobytes()).hexdigest()==rec['alpha_sha256'],f'{cid} #{n}: alpha hash differs')
        need(np.array_equal(old[old[...,3]==0],new[old[...,3]==0]),f'{cid} #{n}: transparent RGB changed')
        need(abs(rec['time_sec']-source['frames'][n-1]['time_sec'])<1e-10,f'{cid} #{n}: frame timing changed')
        masks={}
        for folder in MASKS+(('原色保护蒙版',) if not approved else ()):
            p=target/folder/cid/name
            need(sha(p)==rec['masks_sha256'][folder],f'{cid} #{n}: changed {folder}')
            with Image.open(p) as im:
                need(im.size==tuple(base['transform']['canvas_size']),f'{cid}: mask canvas differs')
                need(im.mode==('P' if folder=='应用蒙版' else 'L'),f'{cid}: mask mode differs')
                masks[folder]=np.asarray(im).copy()
        need(not np.any((masks['裙子蒙版']>0)&(masks['非裙保护蒙版']>0)),f'{cid} #{n}: white eligibility enters protected non-skirt')
        need(not np.any((masks['裙子蒙版']>0)&(masks['上衣保护蒙版']>0)),f'{cid} #{n}: white eligibility enters upper coat')
        diff=np.any(old[...,:3]!=new[...,:3],axis=-1);changed+=int(diff.sum())
        need(int(diff.sum())==rec['changed_rgb_pixels'],f'{cid} #{n}: RGB change count differs')
        need(not np.any(diff & (masks['应用蒙版']==0)),f'{cid} #{n}: RGB changes outside applied materials')
        if not approved:
            guard=masks['原色保护蒙版']>0
            bad=int(np.count_nonzero(diff & guard));protected+=bad
            need(bad==0,f'{cid} #{n}: original colour guard was modified')
            d=rec['diagnostics']
            need(d['skirt_stage_protected_rgb_identical'] and d['global_protected_original_rgb_identical'],f'{cid} #{n}: grading protection contract failed')
        else:
            oldv4=library/'校色样片/v4/人物透明序列'/cid/name
            need(sha(oldv4)==sha(rp),f'{cid} #{n}: accepted pilot was regraded')
            for folder in MASKS:
                need(sha(library/'校色样片/v4'/folder/cid/name)==rec['masks_sha256'][folder],f'{cid} #{n}: pilot mask differs')
        selected=(masks['裙子蒙版']>=250)&(new[...,3]>240)
        hsv=cv2.cvtColor(new[...,:3],cv2.COLOR_RGB2HSV)
        bad_gold=selected&(hsv[...,0]>=10)&(hsv[...,0]<=43)&(hsv[...,1]>45)&(hsv[...,2]>75)
        amount=int(bad_gold.sum());gold+=amount
        need(amount==0,f'{cid} #{n}: residual saturated gold inside opaque white cloth')
        if n%30==0:print(f'{cid}: independent pixel audit {n}/{count}',flush=True)
    videos={}
    # Both encoders preserve source PTS through millisecond concat durations;
    # the exact unquantized timeline remains in every PNG frame record.
    for key,tol in (('alpha_video',.0011),('comparison_video',.0011)):
        p=target/m[key];videos[key]={'path':m[key],'sha256':sha(p),**timing(p,source,tol)}
    videos['alpha_video']['alpha_sample']=alpha_video(target/m['alpha_video'],mp.parent/'frame_000001.png')
    if approved:
        need(videos['alpha_video']['sha256']==sha(library/'校色样片/v4'/m['alpha_video']),f'{cid}: accepted transparent video differs')
    human=review(target,cid,mp,m) if require_review else {'reviewed_frame_count':0,'status':'manual_review_not_requested_in_this_probe'}
    return {'id':cid,'status':'passed','frame_count':count,'metadata_path':mp.relative_to(target).as_posix(),
            'metadata_sha256':sha(mp),'source_metadata_sha256':m['source_metadata_sha256'],'config_sha256':m['config_sha256'],
            'generation':m['generation'],'alpha_identical_frames':count,'transparent_rgb_identical_frames':count,
            'changed_rgb_pixels':changed,'global_protected_changed_pixels':protected,
            'residual_saturated_gold_pixels':gold,'videos':videos,**human}


def main():
    ap=argparse.ArgumentParser(description=__doc__);ap.add_argument('--library',type=Path,default=Path('丽兹素材库'))
    ap.add_argument('--ids',nargs='+');ap.add_argument('--pixels-only',action='store_true');args=ap.parse_args();cv2.setNumThreads(2)
    library=args.library.resolve();source=read(library/'索引/manifest.json');known=[c['id'] for c in source['clips']]
    ids=args.ids or known;need(len(set(ids))==len(ids) and set(ids)<=set(known),'Unknown or duplicate IDs')
    clips=[audit_clip(library,cid,not args.pixels_only) for cid in ids]
    complete=ids==known and not args.pixels_only
    report={'version':1,'status':'passed','scope':'complete_library' if complete else 'selected_clip_probe',
            'generated_at':datetime.now(timezone.utc).isoformat(),'clip_count':len(clips),
            'frame_count':sum(c['frame_count'] for c in clips),'reviewed_frame_count':sum(c['reviewed_frame_count'] for c in clips),
            'source_catalog_sha256':sha(library/'索引/assets.json'),'source_manifest_sha256':sha(library/'索引/manifest.json'),
            'clips':clips}
    dest=library/'统一校色/v1'/('审阅/交付核验.json' if complete else '.cache/核验/selected_'+ '_'.join(ids)+'.json')
    write(dest,report);print(report['scope'],report['clip_count'],report['frame_count'],'passed',flush=True)

if __name__=='__main__':main()
