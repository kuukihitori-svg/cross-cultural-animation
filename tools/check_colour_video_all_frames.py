from pathlib import Path
import datetime, hashlib, json, subprocess, argparse
import av
import imageio_ffmpeg
import numpy as np
from PIL import Image

ap=argparse.ArgumentParser(description='Decode and verify every frame of both colour preview videos.'); ap.add_argument('--id',required=True); ap.add_argument('--library',type=Path,default=Path('丽兹素材库')); args=ap.parse_args(); lib=args.library; target=lib/'统一校色/v1'; cid=args.id
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
mp=target/'人物透明序列'/cid/'metadata.json'
m=json.loads(mp.read_text(encoding='utf8'))
assert m['status']=='export_complete_visual_review_pending'; count=m['source_frame_count']; assert m['frame_count']==count
report={'clip_id':cid,'metadata_sha256':sha(mp),'generated_at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'method':'Decode both delivered videos in display order and compare every decoded frame against its corresponding current PNG or comparison JPEG. Explicit libvpx-vp9 decoder retains alpha. Videos are lossy previews; PNG is the exact alpha delivery.','videos':{}}
for role, key in [('alpha','alpha_video'),('comparison','comparison_video')]:
    path=target/m[key]
    with av.open(str(path)) as container:
        pts=[float(f.pts*f.time_base) for f in container.decode(video=0)]
    assert len(pts)==count
    pts_error=max(abs(a-b['time_sec']) for a,b in zip(pts,m['frames']))
    assert pts_error<=.0011
    first=target/'人物透明序列'/cid/'frame_000001.png' if role=='alpha' else target/'.cache/comparison'/cid/'frame_000001.jpg'
    w,h=Image.open(first).size; channels=4 if role=='alpha' else 3
    args=[imageio_ffmpeg.get_ffmpeg_exe(),'-v','error','-nostdin','-threads','2']
    if role=='alpha':args+=['-c:v','libvpx-vp9']
    args+=['-i',str(path),'-an','-sn','-dn','-threads','2','-fps_mode','passthrough','-pix_fmt','rgba' if role=='alpha' else 'rgb24','-f','rawvideo','-']
    proc=subprocess.Popen(args,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
    rows=[]
    for n in range(1,count+1):
        raw=proc.stdout.read(w*h*channels)
        assert len(raw)==w*h*channels, (role,n,len(raw))
        dec=np.frombuffer(raw,np.uint8).reshape(h,w,channels)
        refpath=target/'人物透明序列'/cid/f'frame_{n:06d}.png' if role=='alpha' else target/'.cache/comparison'/cid/f'frame_{n:06d}.jpg'
        with Image.open(refpath) as im:ref=np.array(im.convert('RGBA' if role=='alpha' else 'RGB'))
        row={'frame':n,'reference_path':refpath.relative_to(target).as_posix(),'reference_sha256':sha(refpath),'decoded_pixels_sha256':hashlib.sha256(raw).hexdigest()}
        if role=='alpha':
            outside=ref[...,3]==0; inside=ref[...,3]>250
            a=float(np.median(dec[...,3][outside])); b=float(np.median(dec[...,3][inside]))
            ra=ref[...,3]>127; da=dec[...,3]>127
            iou=float(np.count_nonzero(ra & da)/np.count_nonzero(ra | da))
            rgb=float(np.abs(dec[inside,:3].astype(np.int16)-ref[inside,:3].astype(np.int16)).mean())
            row.update(transparent_exterior_median=a,opaque_interior_median=b,alpha_silhouette_iou=iou,opaque_rgb_mean_absolute_error=rgb)
            assert a==0 and b>=250 and iou>=.99 and rgb<8,(role,n,row)
        else:
            rgb=float(np.abs(dec.astype(np.int16)-ref.astype(np.int16)).mean())
            row['rgb_mean_absolute_error']=rgb
            assert rgb<8,(role,n,row)
        rows.append(row)
    assert not proc.stdout.read(1),f'{role}: extra video frame'
    error=proc.stderr.read().decode('utf8',errors='replace');assert proc.wait()==0,error
    report['videos'][role]={'path':m[key],'sha256':sha(path),'decoded_frame_count':count,'max_source_pts_error_sec':pts_error,'decoder':'ffmpeg libvpx-vp9' if role=='alpha' else 'ffmpeg h264','frames':rows}
    print(cid,role,count,'frames checked',flush=True)
report['status']='passed_all_frame_video_checks'
out=target/f'审阅/人工复核工作/{cid}_all_frame_video_check.json'
out.write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf8')
print('all-frame video proof',sha(out),flush=True)
