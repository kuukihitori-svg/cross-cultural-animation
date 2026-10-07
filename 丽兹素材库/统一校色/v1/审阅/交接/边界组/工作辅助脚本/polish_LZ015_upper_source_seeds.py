"""015 candidate seeds from actually inspected source physical contours. No recipe/pixels publication."""
import pathlib,json,hashlib,importlib.util,cv2,numpy as np
from PIL import Image,ImageDraw
lib=pathlib.Path('丽兹素材库').resolve();raw=lib/'.cache/sam2-local/prompts/LZ015/image_ba7ce4745211';out=raw.parent/'manual_polish_ba7ce4745211';out.mkdir(exist_ok=True)
sha=lambda p:hashlib.sha256(pathlib.Path(p).read_bytes()).hexdigest()
spec=importlib.util.spec_from_file_location('skin',lib/'.cache/refine_visible_skin_regions.py');m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
meta=json.loads((lib/'人物透明序列/LZ015/metadata.json').read_text(encoding='utf8'))
cf={
(1,4):[[156,322],[168,322],[181,328],[189,334],[192,340],[190,347],[187,354],[180,362],[177,358],[172,353],[166,350],[158,347],[153,345],[153,338]],
(1,5):[[312,332],[319,328],[329,325],[339,323],[342,329],[345,338],[344,346],[338,347],[331,350],[321,357],[317,363],[312,363],[307,358],[304,351],[303,344],[307,337]],
(31,4):[[278,300],[283,297],[291,300],[299,306],[305,313],[304,324],[300,334],[294,341],[289,341],[294,331],[293,323],[287,317],[278,314],[273,314],[268,318],[266,323],[265,320],[266,310],[271,304]],
(61,4):[[535,290],[540,288],[549,290],[556,294],[563,302],[567,311],[567,319],[563,325],[556,330],[548,335],[543,335],[550,326],[553,318],[550,313],[546,309],[538,306],[531,306],[526,309],[522,315],[521,321],[520,318],[520,309],[524,302],[527,297]],
(75,5):[[715,270],[723,266],[734,269],[742,274],[746,281],[749,290],[748,300],[745,307],[739,310],[736,310],[740,305],[741,300],[736,292],[730,287],[723,285],[716,285],[710,289],[707,296],[707,302],[705,302],[704,293],[705,283],[709,276]],
(91,4):[[708,283],[713,283],[719,289],[726,297],[733,307],[734,315],[729,322],[719,328],[710,331],[706,328],[706,320],[702,314],[697,307],[692,303],[689,303],[690,298],[697,294],[702,288]],
(91,5):[[954,283],[961,285],[968,290],[975,296],[980,301],[979,307],[974,307],[967,310],[963,316],[960,323],[955,328],[948,326],[938,322],[936,316],[938,309],[940,302],[946,294],[951,288]],
(121,4):[[772,324],[783,324],[792,328],[802,335],[807,339],[807,345],[803,354],[797,361],[790,363],[786,360],[786,355],[779,352],[770,348],[765,347],[765,340],[768,331]],
(121,5):[[939,331],[945,328],[952,325],[959,324],[962,329],[964,339],[964,348],[961,350],[954,350],[947,354],[937,361],[933,364],[928,363],[923,358],[920,350],[920,342],[926,337]]}
allowed1=[[203,207],[187,212],[177,222],[174,245],[174,254],[172,264],[176,274],[175,286],[176,294],[172,306],[168,316],[164,324],[174,329],[189,339],[204,305],[211,316],[211,326],[205,339],[237,359],[244,341],[265,359],[295,342],[289,324],[288,317],[294,307],[304,333],[328,325],[325,318],[322,311],[315,302],[313,292],[318,282],[321,273],[319,262],[313,250],[311,235],[311,221],[290,211],[274,204]]
def filled(mask):
 result=np.zeros_like(mask);cts,_=cv2.findContours(mask,cv2.RETR_EXTERNAL,cv2.CHAIN_APPROX_SIMPLE)
 cv2.drawContours(result,cts,-1,255,cv2.FILLED);return result
manifest=json.loads((raw/'prompts.json').read_text(encoding='utf8'));manifest['raw_image_manifest_sha256']=sha(raw/'prompts.json');manifest['status']='manually_polished_source_candidates_pending_overlay_check';manifest['manual_changes']=[]
visible={};polys={}
for obj in manifest['objects']:
 if obj['material']!='cuffs':continue
 for p in obj['prompts']:
  n,o=p['frame'],obj['object_id'];rgb=np.array(Image.open(lib/f'.cache/frames/LZ015/frame_{n:06d}.png').convert('RGB'))
  if n not in visible:visible[n]=m.visible_alpha('LZ015',n,rgb.shape[:2],meta)
  mask=np.zeros(rgb.shape[:2],np.uint8);cv2.fillPoly(mask,[np.array(cf[(n,o)],np.int32)],255);mask[visible[n]<=12]=0;polys[(n,o)]=mask
for obj in manifest['objects']:
 for p in obj['prompts']:
  n,o=p['frame'],obj['object_id'];src=pathlib.Path(p['mask_path']);old=np.array(Image.open(src).convert('L'));rgb=np.array(Image.open(lib/f'.cache/frames/LZ015/frame_{n:06d}.png').convert('RGB'))
  if n not in visible:visible[n]=m.visible_alpha('LZ015',n,rgb.shape[:2],meta)
  mask=filled(old)
  if obj['material']=='jacket':
   mask=filled(cv2.morphologyEx(old,cv2.MORPH_CLOSE,np.ones((5,5),np.uint8)))
   if n==1:
    count,labels,stats,_=cv2.connectedComponentsWithStats(mask,8);core=int(labels[310,246]);mask[labels!=core]=0
   if n==121:
    count,labels,stats,_=cv2.connectedComponentsWithStats(mask,8)
    for k in range(1,count):
     if stats[k,cv2.CC_STAT_AREA]<100:mask[labels==k]=0
    cv2.fillPoly(mask,[np.array([[834,285],[893,285],[889,302],[891,317],[903,338],[885,348],[871,358],[859,345],[851,358],[825,340],[831,326],[832,312]],np.int32)],255)
  method='Close 5px source fragmented fold islands, fill actual inspected coat ink holes, source1 remove identified detached hair islands, source121 bridge inspected true waist cloth gap; physical cuff masks cut from coat.'
  if obj['material']=='cuffs':mask=polys[(n,o)];method='Manual original-source complete cuff physical polygon includes back side and shading; preserve original alpha foreground.'
  elif obj['material']=='gloves':
   dark=rgb.max(axis=-1)<140;near=cv2.dilate(mask,np.ones((5,5),np.uint8))>0;mask[((near)&dark)&(visible[n]>12)]=255;method='Inspected glove source dark outline within 2px of candidate, fill actual glove ink holes, cut true physical cuff.'
  for (nn,oo),c in polys.items():
   if nn==n and obj['material']!='cuffs':mask[c>0]=0
  if obj['material']=='jacket' and n in [1,121]:
   allow=np.zeros_like(mask);poly=np.array(allowed1,np.int32)+(np.array([616,2]) if n==121 else 0);cv2.fillPoly(allow,[poly],255);mask[allow==0]=0
  mask[visible[n]<=12]=0;mp=out/src.name;Image.fromarray(mask).save(mp);p['raw_mask_path']=str(src);p['raw_mask_sha256']=p['sha256'];p['mask_path']=str(mp);p['sha256']=sha(mp);p['manual_seed_change']=method
  manifest['manual_changes'].append({'frame':n,'object_id':o,'source_sha256':p['source_sha256'],'raw_sha256':p['raw_mask_sha256'],'new_sha256':p['sha256'],'changed_source_pixels':int(np.count_nonzero(mask!=old)),'method':method,'source_polygon':cf.get((n,o))})
  ys,xs=np.where((mask>0)|(old>0));x0,y0=max(0,int(xs.min())-12),max(0,int(ys.min())-12);x1,y1=min(rgb.shape[1],int(xs.max())+13),min(rgb.shape[0],int(ys.max())+13);crop=rgb[y0:y1,x0:x1];over=crop.copy();sel=mask[y0:y1,x0:x1]>0;over[sel]=(over[sel]*.55+np.array([20,230,130])*.45).astype(np.uint8)
  w,h=crop.shape[1]*4,crop.shape[0]*4;pair=Image.new('RGB',(w*2+12,h+24),'white');pair.paste(Image.fromarray(crop).resize((w,h),Image.Resampling.NEAREST),(0,24));pair.paste(Image.fromarray(over).resize((w,h),Image.Resampling.NEAREST),(w+12,24));ImageDraw.Draw(pair).text((3,3),f'015 source {n} {obj["region"]} physical correction / pending actual QA',fill='black');pair.save(out/f'{n:06d}_{obj["region"]}_inspect.png')
(out/'prompts.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2)+'\n',encoding='utf8');print(out)
