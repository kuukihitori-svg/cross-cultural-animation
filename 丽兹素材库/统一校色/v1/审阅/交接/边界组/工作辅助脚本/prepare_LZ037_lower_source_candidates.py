"""Direct-source lower-limb candidates for static-front LZ037. No delivered edits.
Explicit physical source knee/boot seams constrain local connected candidates;
all source masks/pages remain pending visual review and final RGB audit.
"""
import pathlib,json,hashlib,sys,cv2,numpy as np
from PIL import Image,ImageDraw,ImageFont
lib=pathlib.Path('丽兹素材库');root=lib/'统一校色/v1';cid='LZ037';sys.path.insert(0,str((lib/'.cache').resolve()));from refine_visible_skin_regions import visible_alpha
meta=json.loads((lib/'人物透明序列'/cid/'metadata.json').read_text(encoding='utf8'));dest=root/'.cache/dense_lower_source_candidates'/cid;dest.mkdir(parents=True,exist_ok=True)
roof={
'1':[[[489,542],[497,538],[514,537],[529,537],[534,549]],[[572,552],[577,546],[580,538],[606,538],[620,541]]],
'31':[[[491,541],[499,538],[515,537],[530,538],[535,548]],[[571,552],[577,545],[580,537],[606,538],[620,541]]],
'61':[[[490,541],[497,538],[513,537],[527,538],[534,550]],[[572,553],[578,545],[581,538],[607,538],[620,541]]],
'91':[[[492,542],[500,538],[515,537],[530,538],[535,549]],[[574,552],[578,544],[581,538],[609,538],[623,540]]],
'121':[[[491,542],[499,538],[514,537],[530,538],[535,550]],[[573,552],[578,545],[581,538],[607,538],[620,542]]]
}
cap={
'1':[[[488,597],[496,601],[507,604],[515,604],[524,601],[532,598]],[[577,596],[583,600],[596,602],[609,600],[620,596]]],
'31':[[[488,597],[496,601],[507,604],[513,604],[523,601],[531,598]],[[577,596],[583,600],[596,602],[609,600],[620,596]]],
'61':[[[488,597],[496,601],[507,604],[514,604],[523,601],[531,598]],[[577,596],[584,600],[596,603],[607,601],[620,596]]],
'91':[[[490,597],[498,602],[510,606],[516,605],[525,602],[533,599]],[[579,596],[585,600],[597,603],[610,600],[622,596]]],
'121':[[[489,597],[498,602],[510,606],[516,605],[525,602],[532,599]],[[578,596],[584,600],[595,603],[609,601],[620,596]]]
}
boot_envelopes=[[[484,596],[486,610],[489,640],[493,675],[497,698],[493,714],[490,720],[492,739],[491,765],[490,783],[484,801],[485,812],[491,821],[503,829],[514,831],[524,828],[533,820],[536,805],[533,786],[531,774],[533,754],[530,736],[532,720],[529,704],[531,681],[535,657],[539,628],[539,609],[537,596]], [[574,596],[576,612],[578,634],[581,661],[582,693],[582,710],[577,725],[579,739],[578,761],[578,782],[573,798],[571,809],[574,818],[583,825],[595,831],[607,827],[617,818],[617,802],[613,783],[614,762],[613,740],[615,722],[611,708],[614,681],[618,654],[623,627],[625,610],[624,596]]]
keys=[1,31,61,91,121]
def at(data,n,j):
 lo=max(k for k in keys if k<=n);hi=min(k for k in keys if k>=n);t=0 if lo==hi else (n-lo)/(hi-lo);aa=np.array(data[str(lo)][j],float);bb=np.array(data[str(hi)][j],float);return aa*(1-t)+bb*t
font=ImageFont.truetype('C:/Windows/Fonts/arial.ttf',17);records=[];images=[]
for n in range(1,122):
 source=lib/'.cache/frames'/cid/f'frame_{n:06d}.png';rgb=np.array(Image.open(source).convert('RGB'));h,w=rgb.shape[:2];alpha=visible_alpha(cid,n,(h,w),meta);rr,gg,bb=[rgb[...,j].astype(int) for j in range(3)];v=rgb.max(2);warm=(rr-gg>15)&(rr-bb>24)&(gg-bb>3)&(rr>70)&(alpha>45);yy,xx=np.mgrid[:h,:w];planes={};source_rows={}
 for j in range(2):
  roofline=at(roof,n,j);capline=at(cap,n,j);lo=max(0,int(min(roofline[:,0].min(),capline[:,0].min()))-5);hi=min(w,int(max(roofline[:,0].max(),capline[:,0].max()))+6);top=np.interp(np.arange(w),roofline[:,0],roofline[:,1]);bottom=np.interp(np.arange(w),capline[:,0],capline[:,1]);band=(xx>=lo)&(xx<hi)&(yy>=top-.6)&(yy<=bottom+.6);mask=(warm&band).astype(np.uint8);count,labs,stats,_=cv2.connectedComponentsWithStats(mask,8)
  if count>1:
   k=max(range(1,count),key=lambda k:stats[k,4]);mask=(labs==k).astype(np.uint8);cs,_=cv2.findContours(mask,cv2.RETR_EXTERNAL,cv2.CHAIN_APPROX_SIMPLE);cv2.drawContours(mask,cs,-1,1,cv2.FILLED);mask=cv2.dilate(mask,np.ones((3,3),np.uint8));mask&=band.astype(np.uint8)
  planes[f'knee_{j}']=mask
  env=np.zeros((h,w),np.uint8);cv2.fillPoly(env,[np.round(np.array(boot_envelopes[j])*16).astype(np.int32)],1,shift=4);colour=((rr-bb>=-2)&(rr-gg>=0)) if j==0 else ((bb-rr>=0)&(bb-gg>=0));boot=(env.astype(bool)&colour&(v<180)&(alpha>45)&(yy>=bottom-.8)).astype(np.uint8);count,labs,stats,_=cv2.connectedComponentsWithStats(boot,8);opts=[k for k in range(1,count) if np.any((labs==k)&(yy>790))]
  if opts:
   k=max(opts,key=lambda k:stats[k,4]);boot=(labs==k).astype(np.uint8);cs,_=cv2.findContours(boot,cv2.RETR_EXTERNAL,cv2.CHAIN_APPROX_SIMPLE);cv2.drawContours(boot,cs,-1,1,cv2.FILLED);boot=cv2.dilate(boot,np.ones((3,3),np.uint8));boot&=env;boot&=(yy>=bottom-.8).astype(np.uint8)
  role=['brown_boot','navy_boot'][j];planes[role]=boot;source_rows[j]={'physical_forehem':roofline.tolist(),'physical_boot_rim':capline.tolist(),'candidate_skin_pixels':int(mask.sum()),'candidate_boot_pixels':int(boot.sum())}
  for role_key,part in [(f'knee_{j}',mask),(role,boot)]:
   p=dest/'masks'/role_key/f'frame_{n:06d}.png';p.parent.mkdir(parents=True,exist_ok=True);Image.fromarray(part*255).save(p)
 ov=rgb.copy();skin=planes['knee_0']|planes['knee_1'];sel=skin>0;ov[sel]=np.round(rgb[sel]*.68+np.array([40,230,80])*.32).astype(np.uint8)
 for role,c in [('knee_0',(60,255,70)),('knee_1',(60,255,70)),('brown_boot',(240,110,20)),('navy_boot',(20,220,230))]:
  ct,_=cv2.findContours(planes[role],cv2.RETR_EXTERNAL,cv2.CHAIN_APPROX_SIMPLE);cv2.drawContours(ov,ct,-1,c,1)
 b=(478,526,642,623);size=(328,194);raw=Image.fromarray(rgb).crop(b).resize(size,Image.Resampling.NEAREST);new=Image.fromarray(ov).crop(b).resize(size,Image.Resampling.NEAREST);pair=Image.new('RGB',(656,224),(25,25,25));pair.paste(raw,(0,30));pair.paste(new,(328,30));ImageDraw.Draw(pair).text((3,5),f'LZ037 #{n} SOURCE | CANDIDATE ONLY',font=font,fill='white');images.append(pair)
 records.append({'frame':n,'source_sha256':hashlib.sha256(source.read_bytes()).hexdigest(),'physical_constraints':source_rows,'masks':{role:hashlib.sha256((dest/'masks'/role/f'frame_{n:06d}.png').read_bytes()).hexdigest() for role in planes}})
for i in range(0,len(images),12):
 page=Image.new('RGB',(1312,1344),(235,235,235))
 for k,im in enumerate(images[i:i+12]):page.paste(im,((k%2)*656,(k//2)*224))
 p=dest/'source_pages'/f'{i//12+1:03d}.png';p.parent.mkdir(parents=True,exist_ok=True);page.save(p)
(dest/'manifest.json').write_text(json.dumps({'status':'direct_source_candidates_pending_all_source_page_review','clip_id':cid,'frames':records,'physical_forehem_keys':roof,'physical_boot_rim_keys':cap,'boot_envelopes':boot_envelopes,'notes':'Local exact per-frame RGB components constrained by observed physical source open seams. No closed CC contour interpolation, no graded pixels or alpha edits. Not a pass.'},ensure_ascii=False,indent=2)+'\n',encoding='utf8');print(dest,121,'source candidates only')
