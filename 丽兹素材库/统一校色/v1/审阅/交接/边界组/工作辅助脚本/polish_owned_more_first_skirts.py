"""Independent first-pose cloth seeds after actual source inspection.

These first poses have no completely enclosed human island: hands and both
visible legs open to the silhouette/background. This is not a rule for later
poses. All resulting source overlays and video candidates remain pending QA.
"""
from pathlib import Path
import json,hashlib,importlib.util,cv2,numpy as np
from PIL import Image,ImageDraw,ImageFont
lib=Path('丽兹素材库').resolve();sha=lambda p:hashlib.sha256(Path(p).read_bytes()).hexdigest()
spec=importlib.util.spec_from_file_location('sourcealpha',lib/'.cache/refine_visible_skin_regions.py');vm=importlib.util.module_from_spec(spec);spec.loader.exec_module(vm)
ids=['LZ021','LZ023','LZ027','LZ028','LZ029','LZ032','LZ033','LZ034','LZ037','LZ039','LZ041'];font=ImageFont.truetype('C:/Windows/Fonts/arial.ttf',18)
for cid in ids:
 rawdir=lib/f'.cache/sam2-local/prompts/{cid}/image_6e2c358cff1d';p=rawdir/'000001_true_whole_cloth.png';raw=np.array(Image.open(p).convert('L'))>127
 source=lib/f'.cache/frames/{cid}/frame_000001.png';rgb=np.array(Image.open(source).convert('RGB'));meta=json.loads((lib/f'人物透明序列/{cid}/metadata.json').read_text(encoding='utf8'));alpha=vm.visible_alpha(cid,1,rgb.shape[:2],meta)
 cfgpath=lib/f'统一校色/v1/材质标注/{cid}.json';clip=json.loads(cfgpath.read_text(encoding='utf8'))['clips'][cid];top=np.array(clip['manual_coat_hem_source']['1'],np.int32)
 if cid=='LZ034':
  # Renewed native 5px grid rejects the old y263 endpoint (actual coat).
  top=np.array([[298,312],[305,319],[313,326],[315,310],[322,316],[331,324],[335,324],[345,315],[355,303],[364,291],[371,279],[376,272]],np.int32)
 contours,_=cv2.findContours(raw.astype(np.uint8),cv2.RETR_EXTERNAL,cv2.CHAIN_APPROX_SIMPLE);m=np.zeros(raw.shape,np.uint8);cv2.drawContours(m,contours,-1,255,cv2.FILLED)
 # Actual, separately inspected first-pose coat hem; only a 45px strip.
 curve=np.vstack([top,[top[-1,0],top[-1,1]+45],[top[0,0],top[0,1]+45]])
 cv2.fillPoly(m,[curve],255)
 if cid=='LZ021':
  # Hand-held skirt: source gray rear/front cloth opens along the upper edge.
  # This specific manual path begins to the right of the observed black palm.
  q=[[490,389],[510,392],[530,394],[546,395],[561,388],[574,383],[586,379],[591,364],[598,372],[608,380],[612,381],[621,366],[638,381],[646,378],[660,367],[681,348],[690,360],[700,381],[700,436],[490,436]]
  cv2.fillPoly(m,[np.array(q,np.int32)],255)
 if cid=='LZ034':
  # Native 5px source grid confirms these physical knee/boot seam curves.
  knees=[[[317,461],[327,465],[349,465],[349,497],[319,498],[315,483],[315,466]],[[351,456],[366,459],[369,470],[384,475],[385,505],[377,509],[354,508],[352,495],[351,477]]]
  cv2.fillPoly(m,[np.array(q,np.int32) for q in knees],0)
 if cid in ['LZ027','LZ028']:
  # Individually viewed native first-source grid: cold blue rear cloth is
  # the same skirt object, including the panel between the visible knees.
  rear={'LZ027':[
   [[622,450],[650,450],[650,485],[640,490],[625,487],[621,484]],
   [[517,466],[526,473],[527,482],[536,488],[550,490],[551,497],[560,501],[571,499],[575,493],[575,480],[579,463]],
   [[692,450],[700,456],[724,462],[749,458],[760,458],[757,465],[748,473],[732,480],[714,483],[707,491],[697,498],[692,499],[692,483],[692,467]],
   [[539,427],[536,435],[532,444],[528,452],[537,456],[542,445],[548,430]]],
   'LZ028':[
   [[601,445],[633,445],[634,480],[625,487],[609,489],[601,485]],
   [[496,462],[511,469],[515,478],[526,484],[546,488],[548,496],[559,501],[565,499],[567,485],[568,466]],
   [[671,445],[685,454],[706,461],[737,458],[746,458],[744,465],[736,472],[721,481],[698,485],[692,493],[682,499],[672,497],[672,480]]]}
  cv2.fillPoly(m,[np.array(q,np.int32) for q in rear[cid]],255)
  if cid=='LZ028':
   # Only manual additions in the two actually viewed bare-leg corridors;
   # this is not a full-frame warm-color anatomy classifier.
   rr,gg,bb=rgb.astype(np.int16).transpose(2,0,1)
   true_skin_cue=(rr-bb>25)&(rr-gg>10)&(gg-bb>10)
   leg_corridor=np.zeros(m.shape,bool);leg_corridor[445:493,556:604]=True;leg_corridor[443:493,634:675]=True
   m[true_skin_cue&leg_corridor&~raw]=0
 # Source alpha is evidence about the existing matte, not material identity.
 # Native source inspection establishes these interior white/blue cloth pixels
 # even where the prior matte has alpha 0. Preserve cloth semantics for SAM;
 # the frozen final renderer independently preserves every original alpha.
 out=lib/f'.cache/sam2-local/prompts/{cid}/manual_first_cloth_6e2c358cff1d';out.mkdir(exist_ok=True);mp=out/'skirt_frame_000001.png';Image.fromarray(m).save(mp)
 ov=rgb.copy();sel=m>127;ov[sel]=(ov[sel]*.55+np.array([20,230,130])*.45).astype(np.uint8);yy,xx=np.where(sel);b=(max(0,int(xx.min())-30),max(0,int(yy.min())-60),min(rgb.shape[1],int(xx.max())+31),min(rgb.shape[0],int(yy.max())+70));a=Image.fromarray(rgb).crop(b);z=Image.fromarray(ov).crop(b);sz=(a.width*3,a.height*3);pair=Image.new('RGB',(sz[0]*2,sz[1]+30),'white');pair.paste(a.resize(sz,Image.Resampling.NEAREST),(0,30));pair.paste(z.resize(sz,Image.Resampling.NEAREST),(sz[0],30));ImageDraw.Draw(pair).text((3,3),cid+' original source 1 / independent cloth seed candidate',font=font,fill='black');pair.save(out/'inspection.png')
 prompt={'clip_id':cid,'status':'manually_corrected_source_seed_pending_actual_new_overlay_review','objects':[{'object_id':1,'material':'skirt','region':'true_whole_cloth','prompts':[{'frame':1,'mask_path':str(mp),'sha256':sha(mp),'source_sha256':sha(source)}]}]}
 (out/'prompts.json').write_text(json.dumps(prompt,ensure_ascii=False,indent=2)+'\n',encoding='utf8')
 trace={'clip_id':cid,'frame':1,'status':'source_only_candidate_pending_actual_new_overlay_review','raw_mask_sha256':sha(p),'source_sha256':sha(source),'metadata_sha256':sha(lib/f'人物透明序列/{cid}/metadata.json'),'previous_config_sha256':sha(cfgpath),'mask_sha256':sha(mp),'inspection_sha256':sha(out/'inspection.png'),'prompt_manifest_sha256':sha(out/'prompts.json'),'source_alpha_clip_threshold':15,'source_only_initial_pose_hole_rule':'All enclosing holes in this individually viewed first pose belong to cloth; no such rule is applied to later poses.','removed_source_pixels':int(np.count_nonzero(raw&~sel)),'added_source_pixels':int(np.count_nonzero(sel&~raw)),'tool_sha256':sha(__file__)}
 (out/'source_trace.json').write_text(json.dumps(trace,ensure_ascii=False,indent=2)+'\n',encoding='utf8');print(cid,trace['added_source_pixels'],trace['removed_source_pixels'],flush=True)
