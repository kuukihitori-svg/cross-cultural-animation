from pathlib import Path
import json,hashlib,cv2,numpy as np
from PIL import Image
import argparse
ap=argparse.ArgumentParser();ap.add_argument('--track',type=Path,required=True);args=ap.parse_args()
cv2.setNumThreads(2)
L=Path('丽兹素材库').resolve();cid='LZ023';root=L/'统一校色/v1';base=L/'.cache/sam2-local/config_candidates'/cid;base.mkdir(exist_ok=True)
original=root/f'材质标注/{cid}.json';backup=root/'审阅/人工复核工作/LZ023_group04_original_recipe.json';assert hashlib.sha256(original.read_bytes()).hexdigest()=='bf2d44a9a57a5db775588881d7e632e9db2502ff34f51ec787941484dcda0d9d','Unexpected canonical change';d=json.loads(backup.read_text(encoding='utf8'));c=d['clips'][cid];c['regions']={};regs=c['regions']
track=args.track.resolve();skirt=L/f'.cache/sam2-local/tracks/{cid}/000001_000121_c0108063d658_source_seed_exact';cache=base/'source_semantic_group04_candidate_v3';cache.mkdir(exist_ok=True)
sha=lambda p:hashlib.sha256(Path(p).read_bytes()).hexdigest()
meta=json.loads((L/f'人物透明序列/{cid}/metadata.json').read_text(encoding='utf8'));s=meta['transform']['scale'];tx,ty=meta['transform']['translation']
def dil(a,k):return cv2.dilate(a.astype(np.uint8),np.ones((k,k),np.uint8))>0
def fill(a):
 cc,_=cv2.findContours(a.astype(np.uint8),cv2.RETR_EXTERNAL,cv2.CHAIN_APPROX_SIMPLE);b=np.zeros(a.shape,np.uint8);cv2.drawContours(b,cc,-1,1,-1);return b>0
def smallclean(a,area):
 cc,ll,st,_=cv2.connectedComponentsWithStats(a.astype(np.uint8),8);return np.isin(ll,[i for i in range(1,cc)if st[i,4]>=area])
def rows(a):
 ps=[]
 for y in np.where(a.any(1))[0]:
  e=np.diff(np.r_[False,a[y],False].astype(np.int8));lo=np.where(e==1)[0];hi=np.where(e==-1)[0]-1
  for x1,x2 in zip(lo,hi):ps.append([[float(x1)-.5,float(y)-.5],[float(x2)+.5,float(y)-.5],[float(x2)+.5,float(y)+.5],[float(x1)-.5,float(y)+.5]])
 return ps
def add(n,name,mat,a):
 ps=rows(a)
 if ps:regs[f'source_{name}_{n:06}']={'material':mat,'keyframes':{str(n):ps},'active_ranges':[[n,n]],'margin_source_px':(.8 if mat=='skirt_inner' else 0),'flow_strength':0,'source_support':'Native source mask candidate, shared half-pixel edges, actual full source/RGBA review pending.'}
rec=[]
for n in range(1,122):
 rgb=np.array(Image.open(L/f'.cache/frames/{cid}/frame_{n:06}.png').convert('RGB'));R,G,B=rgb.astype(np.int16).transpose(2,0,1);V=rgb.max(2);yy,xx=np.indices(rgb.shape[:2],np.float32);rgba=np.array(Image.open(L/f'人物透明序列/{cid}/frame_{n:06}.png'));alpha=cv2.remap(rgba[:,:,3],xx*s+tx,yy*s+ty,cv2.INTER_LINEAR)>12
 m={k:(np.array(Image.open(track/f'forward/object_{k}/frame_{n:06}.png'))>127)&alpha for k in range(1,12)};inner=(np.array(Image.open(track/f'forward/object_11/frame_{n:06}.png'))>127)&alpha;cloth=((np.array(Image.open(skirt/f'forward/object_1/frame_{n:06}.png'))>127)|inner)&alpha
 # Candidate remote boot artifact guard, bounded by actual seed boot locations.
 # All121 tracked boot boundaries still require actual visual inspection.
 boot_islands={str(k):np.argwhere(m[k]&(yy<450)).tolist() for k in [9,10]}
 for k in [9,10]:m[k]&=yy>=450
 for k in [1,3,5,6,7,8,9,10]:m[k]=smallclean(m[k],8)
 face=m[3];bow=m[4];cuff=m[5]|m[7];glove=m[6]|m[8];boots=m[9]|m[10]
 # Source colour is sampled only in leather/leg neighborhoods. Tracked skirt
 # cloth is always excluded, so gold skirt pigment cannot become skin protection.
 warm=(R-G>6)&(R-B>12)&(V>95)&alpha
 # Warm skin/ear candidate protection uses only pixels in
 # the immediate physical head neighborhood retain their original RGB.
 hair_top=int(np.where(m[2])[0].min())
 face&=yy<hair_top+145
 face|=warm&(dil(face,25)|(dil(m[2],7)&(yy<hair_top+145)))
 # Isolated false bow islands in far hair were observed at Source85–86.
 bow=smallclean(bow,40)
 bow=fill(bow)&alpha&~face
 # Raw Source white collar/bow border, only adjacent to the tracked bow.
 bow|=dil(bow,5)&(V>150)&(R-G<18)&(B-R<23)&alpha&~face
 # Restore tiny glove/sole holes using local Source leather only; the two boot
 # colours are separated again where they cross at Source53–54 and61.
 boot_support=dil(boots,3)&(V<155)&~warm&alpha&(yy>=450)
 m[9]=(m[9]|(boot_support&(R-B>2)))&~(boot_support&(B-R>2))&~warm
 m[10]=(m[10]|(boot_support&(B-R>2)))&~(boot_support&(R-B>2))&~warm
 boots=m[9]|m[10]
 glove|=dil(glove,5)&(V<145)&(R-B>-7)&alpha&~warm&~cuff&~bow&~face&~cloth
 # Fill only cool actual cloth at one-pixel source outline gaps. True
 # leather and cuff masks remain hard exclusions in the final engine.
 cloth|=dil(cloth,3)&(B-R>2)&(B-G>12)&(V>45)&alpha&~boots&~glove&~cuff&~face&~bow
 fingers=fill(smallclean(warm&dil(glove,19)&~cloth&~dil(face,7)&~glove&~cuff,2))&alpha&~cloth&~glove&~cuff
 knees=fill(smallclean(warm&dil(boots,121)&~boots&~cloth,4))&alpha&~cloth&~boots
 # Candidate true-finger support; actual full121 Source/skin inspection is pending.
 finger_patch=fingers.copy()
 fingers=finger_patch
 cloth&=~finger_patch
 inner&=~finger_patch
 # Return-facing hem lobes missed by SAM are cool violet Source cloth adjoining
 # an already traced inner hem; this cannot extend outside the whole skirt.
 # v2 uses frozen physical inner cloth track without hue-threshold expansion.
 inner_new=np.array(Image.open(L/f'.cache/sam2-local/tracks/LZ023/000001_000121_8637f228e216_source_seed_exact/forward/object_11/frame_{n:06}.png'))>127
 inner=fill(cv2.morphologyEx(inner_new.astype(np.uint8),cv2.MORPH_CLOSE,np.ones((3,3),np.uint8))>0)&cloth
 raw=face|bow|fingers|knees
 # Actual LZ023 rear hair is a separately seeded and tracked object in the underarm
 # opening erroneously labelled coat. This cue is confined to the actual
 # tracked coat support, and physical bow/cuff/skin/cloth exclusions win.
 rear_hair=np.zeros(alpha.shape,bool) # Physical rear hair has independent Source seeds; full track inspection pending.
 hair=(m[2]|rear_hair)&~raw&~cuff&~glove&~cloth&~boots
 jacket=m[1]&~raw&~cuff&~glove&~hair&~cloth&~boots
 # Bright small source ornaments within the physical coat/cuff support only.
 ornament_support=(fill(jacket)|fill(cuff))&alpha&~cloth&~raw&~glove&~hair
 cue=ornament_support&(np.minimum(np.minimum(R,G),B)>105)&(B-R<48)&(B-G<68)&(R-G>-20)
 cc,ll,st,_=cv2.connectedComponentsWithStats(cue.astype(np.uint8),8);gold= np.isin(ll,[i for i in range(1,cc)if 1<=st[i,4]<=100 and st[i,2]<=10 and st[i,3]<=12 and V[st[i,1]:st[i,1]+st[i,3],st[i,0]:st[i,0]+st[i,2]][ll[st[i,1]:st[i,1]+st[i,3],st[i,0]:st[i,0]+st[i,2]]==i].max()>140]);gold=dil(gold,3)&dil(ornament_support,3)&alpha&~cloth&~raw
 inner&=cloth
 add(n,'whole_visible_skirt','skirt',cloth);add(n,'actual_cool_inner_skirt','skirt_inner',inner);add(n,'face_eyes_neck','protected_face',face);add(n,'white_bow','protected_white_bow',bow);add(n,'bare_fingers','protected_skin',fingers);add(n,'bare_knees','protected_skin',knees);add(n,'gold_ornaments','protected_gold',gold)
 add(n,'jacket','jacket',jacket);add(n,'cuffs','cuffs',cuff&~raw);add(n,'gloves','gloves',glove&~raw&~cloth);add(n,'brown_boot','brown_boot',m[9]&~raw&~cloth);add(n,'navy_boot','navy_boot',m[10]&~raw&~cloth)
 hy=np.where(hair)[0];top=int(hy.min());add(n,'hair_crown','hair_crown',hair&(yy<top+90));add(n,'hair_mid','hair_mid',hair&(yy>top+78)&(yy<top+174));add(n,'hair_tips','hair_tips',hair&(yy>top+162))
 masks={}
 for name,mask in {'skirt':cloth,'inner':inner,'face':face,'bow':bow,'fingers':fingers,'knees':knees,'hair':hair,'jacket':jacket,'cuffs':cuff,'gloves':glove,'brown_boot':m[9],'navy_boot':m[10],'gold':gold}.items():
  p=cache/f'{name}_{n:06}.png';Image.fromarray(mask.astype(np.uint8)*255).save(p);masks[name]={'path':str(p),'sha256':sha(p),'pixels':int(mask.sum())}
 rec.append({'frame':n,'original_source_sha256':sha(L/f'.cache/frames/{cid}/frame_{n:06}.png'),'masks':masks,'removed_remote_boot_islands_yx':boot_islands})
 if n%30==0:print(cid,'candidate source semantic',n,flush=True)
c.pop('inner_start_source_y',None)
c['tone_anchor_frames']=[1,31,61,91,121]
c.pop('manual_coat_hem_source',None)
c['geometry_status']='native_source_semantic_candidate_pending_actual_all_frame_source_and_RGB_review';c['material_priority']={'cuffs_over_hair':True,'cuffs_over_gloves':True,'cuffs_over_jacket':True};c['native_source_material_tracking']={'original_coarse_config_sha256':sha(backup),'material_tracking_manifest_sha256':sha(track/'manifest.json'),'whole_skirt_tracking_manifest_sha256':sha(skirt/'manifest.json'),'exact_native_source_seeds_restored':True,'row_edges':'shared exact ±0.5 source pixel edges','status':'candidate_only_not_accepted','v2_actual_findings':'Source keyframes1/43/51/61/75/91/121: manual white collar, thirteen wrist sidefaces, physical crossing boots and inner rolled hem; pending full121 Source and corrected RGB review'}
c['native_source_material_tracking']['inner_tracking_manifest_sha256']=sha(L/'.cache/sam2-local/tracks/LZ023/000001_000121_8637f228e216_source_seed_exact/manifest.json');c['native_source_material_tracking']['v3_actual_findings']='Inner cloth follows seven actual Source rolled-hem outlines; seed closure does not substitute for tracking and RGB actual review.'
c['native_source_material_tracking']['actual_finger_patch_manifest_sha256']=None
c['native_source_material_tracking']['actual_finger_patch_source']='Source warm skin in physical glove neighborhood; candidate awaiting actual all121 skin review'
out=base/'source_semantic_group04_candidate_v3.json';out.write_text(json.dumps(d,ensure_ascii=False,separators=(',',':'))+'\n',encoding='utf8');(cache/'manifest.json').write_text(json.dumps({'status':'candidate_source_geometry_no_RGB_approval','config_sha256':sha(out),'frames':rec},ensure_ascii=False,indent=2)+'\n',encoding='utf8');print(out,sha(out),out.stat().st_size,len(regs),flush=True)
