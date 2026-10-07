"""Merge independently inspected source candidates into ignored RGB-test recipe.
No frozen algorithm or original/delivered pixels are modified. Material labels
with duplicate visible limbs are same-palette unions; no stable anatomical ID
is inferred through occlusion. All final RGB outputs require actual review.
"""
from pathlib import Path
import sys,copy,json,hashlib,cv2,numpy as np,importlib.util
from PIL import Image
sys.path.insert(0,str(Path('tools').resolve()))
from colour_full_masks import _active,_interpolated_polygons,_validate
lib=Path('丽兹素材库').resolve();cid='LZ015';sha=lambda p:hashlib.sha256(Path(p).read_bytes()).hexdigest();base=lib/'.cache/sam2-local/config_candidates/LZ015/sam_skirt_boot_skin_trim.json';cfg=json.loads(base.read_text(encoding='utf8'));clip=cfg['clips'][cid];upper=lib/'.cache/sam2-local/tracks/LZ015/000001_000121_1a1729974c88_manual_seed_exact';guards=lib/'.cache/sam2-local/tracks/LZ015/000001_000121_ca45ae39ff0f_manual_seed_exact_local_physical';cloth=lib/'.cache/sam2-local/tracks/LZ015/000001_000121_9999d2696b25';knees=lib/'.cache/sam2-local/tracks/LZ015/000001_000121_056d20497e6c_manual_seed_exact';hair=lib/'.cache/sam2-local/tracks/LZ015/000001_000121_f6f021b44312_manual_seed_exact';md={q:json.loads((p/'manifest.json').read_text(encoding='utf8')) for q,p in [('upper',upper),('guards',guards),('cloth',cloth),('knees',knees),('hair',hair)]};entries={q:{(x['frame'],x['object_id']):x for x in m['candidates'] if x['direction']=='forward'} for q,m in md.items()};spec=importlib.util.spec_from_file_location('visible_skin',lib/'.cache/refine_visible_skin_regions.py');sm=importlib.util.module_from_spec(spec);spec.loader.exec_module(sm);meta=json.loads((lib/f'人物透明序列/{cid}/metadata.json').read_text(encoding='utf8'));count=meta['frame_count'];previous=copy.deepcopy(clip['regions']);removed={}
for name,region in list(clip['regions'].items()):
 role=region['material'];remove=(role in ['jacket','cuffs'] or (role=='gloves' and region.get('palette_eligible',True)) or role.startswith('hair_') or role in ['protected_face','protected_eyes','protected_gold'] or (role=='protected_skin' and (name.startswith('actual_fingers') or 'physical_naked_leg' in name)))
 if remove:removed[name]=clip['regions'].pop(name)

def fetch(group,n,obj):
 item=entries[group][n,obj];p=lib/item['path'];assert sha(p)==item['sha256'];return np.array(Image.open(p).convert('L'))>127,item['sha256']
def old_union(role,n,shape):
 binary=np.zeros(shape,np.uint8)
 for reg in previous.values():
  if reg['material']!=role or not _active(reg,n,count):continue
  pts,*_=_interpolated_polygons(reg,n);tmp=np.zeros(shape,np.uint8);cv2.fillPoly(tmp,[np.rint(p).astype(np.int32) for p in pts],1);radius=int(np.ceil(float(reg.get('margin_source_px',.8))))
  if radius:tmp=cv2.dilate(tmp,np.ones((radius*2+1,radius*2+1),np.uint8))
  binary|=tmp
 return binary>0

def exact_poly(mask):
 # Preserve every physical enclosed hole within the same material. Using a
 # different protection role for RGB holes would not subtract its palette.
 contours,_=cv2.findContours(mask.astype(np.uint8),cv2.RETR_EXTERNAL,cv2.CHAIN_APPROX_SIMPLE);p=[x.reshape(-1,2).tolist() for x in contours if len(x)>=3];fill=np.zeros(mask.shape,np.uint8)
 if p:cv2.fillPoly(fill,[np.array(x,np.int32) for x in p],1)
 if np.any((fill>0)!=mask):
  p=[]
  for y in range(mask.shape[0]):
   xx=np.flatnonzero(mask[y]);starts=xx[np.r_[True,np.diff(xx)>1]] if len(xx) else [];ends=xx[np.r_[np.diff(xx)>1,True]] if len(xx) else []
   for x0,x1 in zip(starts,ends):p.append([[int(x0)-.5,y-.5],[int(x1)+.5,y-.5],[int(x1)+.5,y+.5],[int(x0)-.5,y+.5]])
  recon=np.zeros(mask.shape,np.uint8)
  # Continuous closed source pixel cells; integer rounding of cell boundaries
  # is not the centre-sampling convention used here or by scaled AA rendering.
  for q in p:
   yy=int(round((q[0][1]+q[2][1])/2));xa=int(round(q[0][0]+.5));xb=int(round(q[1][0]-.5));recon[yy,xa:xb+1]=1
  assert not np.any((recon>0)!=mask),'Source run reconstruction changed pixels'
 return p

def add(name,role,n,mask,bindings):
 p=exact_poly(mask)
 if not p:return
 clip['regions'][f'exact_{name}_{n:06d}']={'material':role,'flow_strength':0,'margin_source_px':0,'active_ranges':[[n,n]],'keyframes':{str(n):p},'contour_source':'Original-source binary geometry; per-frame RGBA review pending.','candidate_inputs':bindings}
rows=[]
knees=knees.with_name(knees.name+'_physical_lower_roi')
md['knees']=json.loads((knees/'manifest.json').read_text(encoding='utf8'))
entries['knees']={(x['frame'],x['object_id']):x for x in md['knees']['candidates'] if x['direction']=='forward'}
for n in range(1,count+1):
 src=lib/f'.cache/frames/{cid}/frame_{n:06d}.png';rgb=np.array(Image.open(src).convert('RGB'));va=sm.visible_alpha(cid,n,rgb.shape[:2],meta);ms={};inputs={}
 for o in range(1,6):ms[o],inputs[f'upper_{o}']=fetch('upper',n,o)
 f,inputs['finger']=fetch('guards',n,1);face,inputs['face']=fetch('guards',n,2);skirt,inputs['skirt']=fetch('cloth',n,1)
 # Only this actually inspected spurious SOURCE pixel is removed.
 if n==12:ms[3][581,197]=False
 k1,inputs['knee_1']=fetch('knees',n,1);k2,inputs['knee_2']=fetch('knees',n,2);skin_lower=k1|k2;whole_hair,inputs['hair']=fetch('hair',n,1);fold_patch=np.zeros(skirt.shape,np.uint8)
 if n in [49,50]:
  ps=np.array([[501,444],[512,447],[518,450],[521,453],[519,458],[515,463],[509,468],[499,468],[486,465],[484,463],[490,455],[495,448]],np.int32)
  if n==50:ps+=np.array([2,1],np.int32)
  cv2.fillPoly(fold_patch,[ps],1);skin_lower&=fold_patch==0
 if n in [49,50]:
  # Native source confirms this lit triangle is bare skin behind the curl.
  ps_skin=np.array([[468,435],[478,435],[490,438],[499,441],[495,447],[491,453],[486,459],[482,464],[471,464],[468,460]],np.int32)
  if n==50:ps_skin+=np.array([2,1],np.int32)
  cv2.fillPoly(skin_lower.view(np.uint8),[ps_skin],1)
 if n in [37,38]:
  # Observed inter-leg blue fragment belongs to the rear skirt.
  vv=rgb.astype(np.int16);skin_lower&=~((vv[:,:,2]-vv[:,:,0]>15)&(vv[:,:,2]-vv[:,:,1]>2))
 if n==40:skin_lower[554:]=False # Actually inspected isolated boot-shine pixels.
 cf=ms[4]|ms[5];gloves=(ms[2]|ms[3])&~cf;coat=ms[1]&~cf&~gloves;bow=old_union('protected_white_bow',n,skirt.shape);fg=va>15
 coat&=fg;cf&=fg;gloves&=fg
 r,g,b=rgb.astype(np.int16).transpose(2,0,1);metal=((np.minimum(r,g)-b)>3)&(np.maximum(r,g)>80)&(abs(r-g)<65)&(coat|cf|bow);metal|=((np.minimum(np.minimum(r,g),b)>155)&(np.maximum(np.maximum(r,g),b)-np.minimum(np.minimum(r,g),b)<45)&coat);metal=cv2.dilate(metal.astype(np.uint8),np.ones((5,5),np.uint8))>0;metal&=fg
 # Existing hair annotations are not declared accurate. Their candidate
 # support is clipped against true visible upper materials and actual face;
 # unresolved missed hair/old topology remain for actual final RGB review.
 occupied=coat|cf|gloves|face|f|bow|skirt|metal
 # Whole original hair track supersedes unmatched old contour correspondence.
 # Source blue cue is confined to the actual tracked hair neighborhood and
 # excluded from independently inspected visible upper materials. This is
 # a candidate correction for missed blue curls, never an automatic pass.
 blue_missing=(b-r>18)&(b-g>2)&fg&~occupied&(cv2.dilate(whole_hair.astype(np.uint8),np.ones((71,71),np.uint8))>0)
 whole_hair|=blue_missing
 crown=old_union('hair_crown',n,skirt.shape)&whole_hair&fg&~occupied
 mid=whole_hair&fg&~occupied&~crown
 for name,role,m in [('whole_coat','jacket',coat),('cuffs_union','cuffs',cf),('gloves_union','gloves',gloves),('whole_face','protected_face',face),('bare_fingers','protected_skin',f),('visible_bare_knees','protected_skin',skin_lower),('actual_curled_front_cloth','skirt',(fold_patch>0)&fg),('physical_coat_cuff_gold','protected_gold',metal),('trimmed_hair_crown','hair_crown',crown),('trimmed_hair_mid','hair_mid',mid)]:add(name,role,n,m,inputs)
 rows.append({'frame':n,'source_sha256':sha(src),'input_mask_sha256':inputs,'coat_source_pixels':int(coat.sum()),'cuff_source_pixels':int(cf.sum()),'glove_source_pixels':int(gloves.sum()),'face_source_pixels':int(face.sum()),'bare_finger_source_pixels':int(f.sum()),'gold_source_pixels':int(metal.sum())})
for name,region in clip['regions'].items():
 if name.startswith('exact_visible_bare_knees_'):region['margin_source_px']=1.0
 if region['material']=='skirt' and name.startswith('sam_whole_skirt_first_'):region['margin_source_px']=5
clip['material_priority']={'cuffs_over_hair':True,'cuffs_over_gloves':True,'cuffs_over_jacket':True};clip['tone_anchor_frames']=[1,31,61,91,121];clip['geometry_status']='independent_source_candidate_merge_pending_actual_RGB_review';clip['exact_source_candidate_merge']={'status':'ignored_candidate_only_pending_actual_RGBA_review','base_candidate_recipe_sha256':sha(base),'upper_manifest_sha256':sha(upper/'manifest.json'),'guard_manifest_sha256':sha(guards/'manifest.json'),'skirt_manifest_sha256':sha(cloth/'manifest.json'),'merge_script_sha256':sha(__file__),'source_candidate_records':rows,'removed_previous_regions':removed,'anatomical_track_identity':'Glove/cuff IDs merge by material; model assigns same visible arm to multiple IDs during occlusion, no stable left/right claim.','tiny_spurious_pixel_removed':{'frame':12,'object_id':3,'source_xy':[197,581]},'hair_manifest_sha256':sha(hair/'manifest.json'),'knee_manifest_sha256':sha(knees/'manifest.json'),'remaining':['Exact gold, tiny face/finger corrections and all final RGBA need actual review.','Whole-source hair tracking remains a candidate requiring all-frame actual RGB review.','Source49/50 warm triangle is treated as visible skin after renewed native inspection; only gray returned cloth fold is patched. Exact lower skin remains candidate.']};_validate(cfg,clip,count);out=lib/'.cache/sam2-local/config_candidates/LZ015/exact_hair_knees_cloth_rgb_candidate.json';out.write_text(json.dumps(cfg,ensure_ascii=False,indent=2)+'\n',encoding='utf8');print(out,sha(out),len(clip['regions']))
