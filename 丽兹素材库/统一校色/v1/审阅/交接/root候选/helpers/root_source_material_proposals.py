from pathlib import Path
import json,hashlib,sys,cv2,numpy as np
from PIL import Image
L=Path('丽兹素材库').resolve();cid=sys.argv[1];cfg=L/f'统一校色/v1/材质标注/{cid}.json';cl=json.loads(cfg.read_text(encoding='utf8'))['clips'][cid];regs=cl['regions'];H=lambda p:hashlib.sha256(Path(p).read_bytes()).hexdigest()
groups=[('source_coat','jacket',['jacket_body','sleeve_left','sleeve_right']),('source_whole_hair','hair_mid',[k for k,r in regs.items()if r['material'].startswith('hair_')]),('source_face','protected_face',['face','neck']),('source_white_bow','protected_white_bow',['white_bow']),('source_left_cuff','cuffs',['cuff_left']),('source_left_glove','gloves',['glove_left']),('source_right_cuff','cuffs',['cuff_right']),('source_right_glove','gloves',['glove_right']),('source_brown_boot','brown_boot',['boot_brown']),('source_navy_boot','navy_boot',['boot_navy'])]
seeds=[]
for n in [1,30,60,91,121]:
    rgb=np.array(Image.open(L/f'.cache/frames/{cid}/frame_{n:06}.png').convert('RGB'));h,w=rgb.shape[:2];R,G,B=rgb.astype(np.int16).transpose(2,0,1);V=rgb.max(2)
    for oid,(name,material,keys)in enumerate(groups,1):
        polys=[];positive=[];support=np.zeros((h,w),np.uint8)
        for key in keys:
            rr=regs[key];ns=sorted(map(int,rr['keyframes']));nn=min(ns,key=lambda x:abs(x-n));ps=rr['keyframes'][str(nn)];local=np.zeros((h,w),np.uint8);cv2.fillPoly(local,[np.rint(p).astype(np.int32)for p in ps],1);support|=local;polys+=ps
            cue=local>0
            if material in ['jacket','hair_mid']:cue&=(B-R>9)&(B-G>7)&(V>45)
            elif material=='protected_face':cue&=(R-G>15)&(R-B>25)&(V>85)
            elif material in ['gloves','brown_boot']:cue&=(V<125)&(R-G>-6)
            elif material=='navy_boot':cue&=(V<140)&(B-R>3)
            elif material in ['cuffs','protected_white_bow']:cue&=(V>90)&(B-R<50)
            if not cue.any():cue=local>0
            dist=cv2.distanceTransform(cue.astype(np.uint8),cv2.DIST_L2,5);y,x=np.unravel_index(dist.argmax(),dist.shape);positive.append([int(x),int(y)])
        pp=np.concatenate([np.array(p)for p in polys]);x0,y0=np.floor(pp.min(0)).astype(int)-5;x1,y1=np.ceil(pp.max(0)).astype(int)+6
        # Bounding boxes and source colour cues only propose local geometry;
        # no source semantics or approval is inferred from prediction scores.
        box=[max(0,int(x0)),max(0,int(y0)),min(w,int(x1)),min(h,int(y1))];negative=[]
        for other in ['face','white_bow','cuff_left','cuff_right','glove_left','glove_right']:
            if other in keys:continue
            rr=regs[other];nn=min(map(int,rr['keyframes']),key=lambda x:abs(x-n));p=np.array(rr['keyframes'][str(nn)][0]);xy=p.mean(0)
            if box[0]<xy[0]<box[2]and box[1]<xy[1]<box[3]:negative.append(xy.tolist())
        seeds.append({'frame':n,'object_id':oid,'region':name,'material':material,'box':box,'positive':positive,'negative':negative,'crop_pad':16,'basis':'Existing source geometry is only a local envelope. Points and predicted boundaries need actual source crop/native review.'})
out=L/f'.cache/sam2-local/{cid}_root_material_specs.json';out.write_text(json.dumps({'status':'geometry_candidates_only_pending_actual_source_review','basis_config_sha256':H(cfg),'clips':[{'clip_id':cid,'seeds':seeds}]},ensure_ascii=False,indent=2)+'\n',encoding='utf8');print(out,H(out),len(seeds),flush=True)
