"""Source-RGB candidate contours inside explicit local anatomy envelopes.

This utility writes only candidate source polygons. Its report and overlays
are not visual approval; the owner must compare source and resulting RGB.
"""
import sys,json,pathlib,hashlib,cv2,numpy as np
from PIL import Image
sys.path.insert(0,str(pathlib.Path('tools').resolve()))
from colour_full_masks import _interpolated_polygons, _active
lib=pathlib.Path('丽兹素材库');sample=lib/'统一校色/v1';cache=sample/'.cache/skin_candidates';cache.mkdir(exist_ok=True)

def visible_alpha(cid,n,shape,meta):
 a=np.asarray(Image.open(lib/'人物透明序列'/cid/f'frame_{n:06d}.png').convert('RGBA'))[...,3]
 s=meta['transform']['scale'];tx,ty=meta['transform']['translation']
 return cv2.warpAffine(a,np.array([[1/s,0,-tx/s],[0,1/s,-ty/s]],np.float32),(shape[1],shape[0]),flags=cv2.INTER_NEAREST)

def trace_candidate(rgb,visible,poly,extra=18):
 shape=rgb.shape[:2];points=np.asarray(poly,np.float32);lo=np.floor(points.min(axis=0)).astype(int)-extra;hi=np.ceil(points.max(axis=0)).astype(int)+extra+1
 lo=np.maximum(lo,0);hi=np.minimum(hi,[shape[1],shape[0]]);x0,y0=lo;x1,y1=hi
 crop=rgb[y0:y1,x0:x1].astype(np.int16);r,g,b=crop[...,0],crop[...,1],crop[...,2]
 # Strict warm seeds exclude lilac cloth. Broad shadow candidates remain
 # confined to this independently specified knee/finger envelope.
 strict=(r-g>26)&(r-b>34)&(g-b>12)&(r>100)
 broad=(r-g>8)&(r-b>20)&(g-b>8)&(r>70)&(visible[y0:y1,x0:x1]>100)
 # The gold/pink printed cloth can share skin RGB and touch the leg across
 # the compressed black hem line. Locate that existing local hem transition
 # before connected-component growth; a global warm component is not anatomy.
 prior_full=np.zeros(broad.shape,np.uint8);cv2.fillPoly(prior_full,[np.rint(points-lo).astype(np.int32)],1)
 value=crop.max(axis=-1).astype(np.float32);top=np.where(prior_full,np.arange(crop.shape[0])[:,None],np.inf).min(axis=0)
 fallback=float(points[:,1].min()-y0)-5
 cut=np.full(crop.shape[1],fallback,np.float32)
 for xx in range(crop.shape[1]):
  ref=top[xx] if np.isfinite(top[xx]) else fallback+5
  start=max(1,int(ref)-20);end=min(crop.shape[0]-8,int(ref)+17);scores=[]
  for yy in range(start,end):
   below=crop[yy+2:yy+8,xx].mean(axis=0)
   if below[0]-below[1]<6 or below[1]-below[2]<8 or below.max()<80:continue
   drop=value[yy-1,xx]-value[yy,xx]
   if drop<20:continue
   scores.append((float(drop)-.35*abs(yy-ref),yy))
  if scores:cut[xx]=max(scores)[1]-1
 cut=cv2.medianBlur(cut[None,:],5)[0]
 broad&=np.arange(crop.shape[0])[:,None]>=cut[None,:]
 broad=cv2.morphologyEx(broad.astype(np.uint8),cv2.MORPH_CLOSE,np.ones((3,3),np.uint8))
 prior=np.zeros(broad.shape,np.uint8);cv2.fillPoly(prior,[np.rint(points-lo).astype(np.int32)],1)
 count,labels,stats,_=cv2.connectedComponentsWithStats(broad,8)
 scores=[]
 for k in range(1,count):
  component=labels==k;seeds=int((component&strict).sum());overlap=int((component&(prior>0)).sum())
  if stats[k,cv2.CC_STAT_AREA]<12 or seeds<8 or overlap<3:continue
  scores.append((overlap+seeds*.08,k))
 if not scores:return None,{'status':'no_qualified_local_component'}
 _,chosen=max(scores);mask=(labels==chosen).astype(np.uint8)
 contours,_=cv2.findContours(mask,cv2.RETR_EXTERNAL,cv2.CHAIN_APPROX_SIMPLE);contour=max(contours,key=cv2.contourArea)
 # Fill only the chosen visible skin component's interior ink/shading holes,
 # then retain the one-pixel source dark outline around that component.
 filled=np.zeros(mask.shape,np.uint8);cv2.drawContours(filled,[contour],-1,1,cv2.FILLED)
 filled=cv2.dilate(filled,np.ones((3,3),np.uint8));filled&=(visible[y0:y1,x0:x1]>20).astype(np.uint8)
 contours,_=cv2.findContours(filled,cv2.RETR_EXTERNAL,cv2.CHAIN_APPROX_SIMPLE);contour=max(contours,key=cv2.contourArea)
 approx=cv2.approxPolyDP(contour,.35,True).reshape(-1,2)+lo
 if len(approx)<3:return None,{'status':'degenerate_candidate'}
 return approx.astype(float).tolist(),{'status':'candidate_needs_visual_review','vertices':len(approx),'source_pixels':int(filled.sum()),'source_roi':[int(x0),int(y0),int(x1),int(y1)]}

def main():
 all_frames='--all-frames' in sys.argv;ids=[s for s in sys.argv[1:] if s.startswith('LZ')]
 for cid in ids:
  path=sample/'材质标注'/f'{cid}.json';cfg=json.loads(path.read_text(encoding='utf8'));clip=cfg['clips'][cid];meta=json.loads((lib/'人物透明序列'/cid/'metadata.json').read_text(encoding='utf8'))
  folder=cache/cid;folder.mkdir(exist_ok=True);before=folder/'before_config.json'
  if not before.exists():before.write_bytes(path.read_bytes())
  # Always propose from unchanged source key geometry, never recursively from
  # the previous frame's candidate contour.
  prior_cfg=json.loads(before.read_text(encoding='utf8'))['clips'][cid]
  numbers=list(range(1,meta['frame_count']+1)) if all_frames else clip['source_keyframe_review']['frames']
  report=[]
  for n in numbers:
   rgb=np.asarray(Image.open(lib/'.cache/frames'/cid/f'frame_{n:06d}.png').convert('RGB'));visible=visible_alpha(cid,n,rgb.shape[:2],meta)
   for name,region in prior_cfg['regions'].items():
    if not name.startswith('knee_skin') or not _active(region,n,meta['frame_count']):continue
    polys,_,_,_=_interpolated_polygons(region,n);candidate,diag=trace_candidate(rgb,visible,polys[0])
    report.append({'frame':n,'region':name,**diag})
    if candidate is not None:
     clip['regions'][name]['keyframes'][str(n)]=[candidate];clip['regions'][name]['margin_source_px']=.25
  clip['geometry_status']='local_source_skin_candidates_pending_visual_full_frame_review'
  clip['skin_candidate_method']={'source_rgb_readonly':True,'local_explicit_anatomy_roi_only':True,'independent_frame_candidates':True,'frames':numbers,'review_status':'pending_actual_visual_comparison','prior_config_sha256':hashlib.sha256(before.read_bytes()).hexdigest()}
  path.write_text(json.dumps(cfg,ensure_ascii=False,indent=2)+'\n',encoding='utf8');(folder/'report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf8')
  print(cid,'candidate frames',len(numbers),'success',sum(r['status']=='candidate_needs_visual_review' for r in report),'missing',sum(r['status']!='candidate_needs_visual_review' for r in report),'config',hashlib.sha256(path.read_bytes()).hexdigest(),flush=True)

if __name__=='__main__':
 main()
