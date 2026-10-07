"""Own-clip ignored source candidate corrections, never a publication or pass."""
from pathlib import Path
import json,hashlib,importlib.util,copy,cv2,numpy as np
from PIL import Image,ImageDraw
lib=Path('丽兹素材库').resolve();raw=lib/'.cache/sam2-local/prompts/LZ016/image_3bb8254f3ac7';hair=raw.parent/'image_a19a3bac1db4';bow=raw.parent/'image_4972fcd1c8b1';out=raw.parent/'manual_polish_independent_3bb8254f3ac7';out.mkdir(exist_ok=True);sha=lambda p:hashlib.sha256(Path(p).read_bytes()).hexdigest()
sp=importlib.util.spec_from_file_location('skin',lib/'.cache/refine_visible_skin_regions.py');sk=importlib.util.module_from_spec(sp);sp.loader.exec_module(sk);meta=json.loads((lib/'人物透明序列/LZ016/metadata.json').read_text(encoding='utf8'))
cf={
(1,4):[[174,331],[181,332],[190,336],[198,341],[205,346],[207,351],[205,358],[201,365],[196,371],[191,370],[191,366],[190,364],[183,359],[177,357],[169,355],[165,356],[165,351],[167,344],[170,337]],
(1,5):[[349,336],[358,333],[369,334],[373,337],[375,344],[376,352],[374,357],[370,358],[363,360],[356,365],[349,370],[343,374],[339,371],[334,364],[331,358],[329,354],[330,349],[333,345],[340,340]],
(31,4):[[157,306],[163,307],[170,313],[177,320],[183,327],[185,332],[182,339],[178,345],[170,351],[163,357],[159,355],[162,346],[160,340],[156,335],[150,330],[145,327],[141,326],[142,320],[148,313],[153,309]],
(31,5):[[408,311],[412,314],[417,320],[422,325],[427,329],[428,333],[425,339],[421,345],[416,352],[408,358],[405,358],[399,354],[395,349],[393,343],[394,337],[399,330],[402,324],[405,318]],
(61,4):[[307,274],[314,276],[321,281],[327,287],[331,293],[334,299],[332,306],[327,314],[319,319],[313,320],[309,316],[310,310],[310,306],[306,299],[301,295],[295,291],[288,290],[285,293],[284,289],[289,283],[296,277],[302,274]],
(61,5):[[550,274],[555,277],[560,282],[566,287],[568,293],[567,300],[564,308],[558,314],[551,316],[545,314],[541,311],[540,307],[545,301],[549,295],[551,287],[549,280]],
(75,4):[[606,278],[611,280],[617,284],[622,288],[625,291],[624,296],[620,303],[615,310],[611,319],[604,323],[598,321],[591,319],[586,316],[583,312],[584,306],[587,300],[592,292],[599,282]],
(75,5):[[321,301],[325,303],[325,309],[328,316],[334,322],[341,326],[348,326],[352,323],[351,330],[347,335],[339,340],[332,344],[326,345],[320,342],[315,340],[311,335],[308,329],[307,322],[311,315],[316,307]],
(91,4):[[355,314],[360,322],[365,329],[372,333],[380,335],[387,335],[394,332],[398,327],[399,318],[400,316],[402,326],[400,335],[396,343],[390,348],[383,352],[375,352],[370,348],[365,343],[362,338],[358,330],[354,324]],
(91,5):[[313,318],[322,320],[330,325],[336,330],[340,335],[340,340],[336,346],[331,353],[325,360],[320,363],[317,362],[317,357],[318,351],[317,345],[313,340],[308,337],[302,336],[298,338],[296,340],[294,341],[294,336],[297,329],[300,324],[307,320]]}
cf[(121,4)]=cf[(1,4)];cf[(121,5)]=cf[(1,5)]
def filled(a):
    result=np.zeros_like(a);cts,_=cv2.findContours(a,cv2.RETR_EXTERNAL,cv2.CHAIN_APPROX_SIMPLE);cv2.drawContours(result,cts,-1,255,cv2.FILLED);return result
def poly(shape,points):
    a=np.zeros(shape,np.uint8);cv2.fillPoly(a,[np.array(points,np.int32)],255);return a
m=copy.deepcopy(json.loads((raw/'prompts.json').read_text(encoding='utf8')));hm=json.loads((hair/'prompts.json').read_text(encoding='utf8'));bm=json.loads((bow/'prompts.json').read_text(encoding='utf8'));m['objects']=[o if o['object_id']!=6 else hm['objects'][0] for o in m['objects']]+bm['objects'];m['raw_manifests']=[{'path':str(x),'sha256':sha(x)} for x in (raw/'prompts.json',hair/'prompts.json',bow/'prompts.json')];m['status']='independent_source_polished_candidates_pending_actual_overlay_check';m['corrections']=[]
inputs={(p['frame'],o['object_id']):p for o in m['objects'] for p in o['prompts']};rs={};srcs={};alphas={}
for n in (1,31,61,75,91,121):
    rgb=np.array(Image.open(lib/f'.cache/frames/LZ016/frame_{n:06d}.png').convert('RGB'));srcs[n]=rgb;alphas[n]=sk.visible_alpha('LZ016',n,rgb.shape[:2],meta);allowed=alphas[n]>12;shape=rgb.shape[:2];R,G,B=[rgb[...,i].astype(int) for i in range(3)];warm=(R-B>10)&(R-G>8)&(G-B>4)
    for oid in range(1,10):
        if (n,oid) not in inputs:continue
        p=inputs[(n,oid)];old=np.array(Image.open(p['mask_path']).convert('L'));mask=filled(cv2.morphologyEx(old,cv2.MORPH_CLOSE,np.ones((3,3),np.uint8)))
        if oid in (4,5):mask=poly(shape,cf[(n,oid)])
        if oid in (2,3):mask[(cv2.dilate(mask,np.ones((5,5),np.uint8))>0)&(rgb.max(-1)<140)&allowed]=255
        if oid in (7,8):
            box=p['actual_source_spec']['box'];roi=np.zeros(shape,bool);roi[max(0,box[1]-1):box[3]+2,max(0,box[0]-1):box[2]+2]=True
            if oid==7 and n==75:mask[:]=0
            mask[warm&roi&allowed]=255;mask=filled(mask)
            near=cv2.dilate(mask,np.ones((3,3),np.uint8))>0;mask[near&roi&allowed]=255
        if oid==9:
            # Only candidate-local bright white cloth completion inside physical chest ROI.
            box=p['actual_source_spec']['box'];roi=np.zeros(shape,bool);roi[box[1]:box[3]+1,box[0]:box[2]+1]=True
            near=cv2.dilate(mask,np.ones((21,21),np.uint8))>0;white=(rgb.min(-1)>155)&(rgb.max(-1)-rgb.min(-1)<65);mask[near&roi&white&allowed]=255;mask=filled(mask)
        mask[~allowed]=0;rs[(n,oid)]=mask
    cuffs=(rs[(n,4)]>0)|(rs[(n,5)]>0);skin=(rs[(n,7)]>0)|(rs[(n,8)]>0);bowmask=rs.get((n,9),np.zeros(shape,np.uint8))>0
    for oid in (1,2,3):rs[(n,oid)][cuffs|skin|bowmask]=0
    # Recover actual blue hair only inside this observed upper hair ROI, outside the accurate physical non-hair supports.
    occupied=cuffs|skin|bowmask|(rs[(n,1)]>0)|(rs[(n,2)]>0)|(rs[(n,3)]>0);mask=rs[(n,6)];spec=inputs[(n,6)]['actual_source_spec'];box=spec['box'];roi=np.zeros(shape,bool);roi[box[1]:box[3]+1,box[0]:box[2]+1]=True
    mask[roi&allowed&~occupied&(B-R>10)&(B-G>5)]=255
    if n in (1,121):
        crown=np.zeros(shape,bool);crown[99:213,220:323]=True;mask[crown&allowed&~occupied]=255
    mask[occupied]=0;rs[(n,6)]=mask
for obj in m['objects']:
    for p in obj['prompts']:
        n,oid=p['frame'],obj['object_id'];oldpath=Path(p['mask_path']);old=np.array(Image.open(oldpath).convert('L'));mask=rs[(n,oid)];new=out/oldpath.name;Image.fromarray(mask).save(new);p.update({'raw_mask_path':str(oldpath),'raw_mask_sha256':p['sha256'],'mask_path':str(new),'sha256':sha(new),'manual_source_candidate':True});m['corrections'].append({'frame':n,'object_id':oid,'source_sha256':p['source_sha256'],'changed_source_pixels':int(np.count_nonzero(mask!=old)),'physical_cuff_polygon':cf.get((n,oid)),'note':'Original source proposals, own-clip physical cuff gray side contour, enclosed texture holes and locally observed skin/white regions corrected. Pending actual native inspection, not output approval.'})
        b=p['actual_source_spec']['box'];x0,y0,x1,y1=max(0,b[0]-12),max(0,b[1]-12),min(mask.shape[1],b[2]+13),min(mask.shape[0],b[3]+13);crop=srcs[n][y0:y1,x0:x1];over=crop.copy();select=mask[y0:y1,x0:x1]>0;over[select]=(over[select]*.55+np.array([20,230,130])*.45).astype(np.uint8);scale=4;w,h=crop.shape[1]*scale,crop.shape[0]*scale;pair=Image.new('RGB',(2*w+12,h+24),'white');pair.paste(Image.fromarray(crop).resize((w,h),Image.Resampling.NEAREST),(0,24));pair.paste(Image.fromarray(over).resize((w,h),Image.Resampling.NEAREST),(w+12,24));ImageDraw.Draw(pair).text((3,3),f'LZ016 #{n} {obj["region"]} original / physically polished CANDIDATE',fill='black');pair.save(out/f'{n:06d}_{obj["region"]}_inspect.png')
(out/'prompts.json').write_text(json.dumps(m,ensure_ascii=False,indent=2)+'\n',encoding='utf8');print(out,sha(out/'prompts.json'))
