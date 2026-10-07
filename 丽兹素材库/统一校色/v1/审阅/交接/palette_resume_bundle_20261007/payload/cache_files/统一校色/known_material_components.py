"""Supervised material contours inside an explicitly identified source ROI.

The caller owns anatomical identity, source ROI, visible frame ranges and all
visual review.  Colour cues train local GrabCut only.  They never locate a
person/limb globally, grade RGB, change alpha or replace a visual boundary check.
"""
from pathlib import Path
import json
import cv2,numpy as np
from PIL import Image,ImageDraw,ImageFont
LIB=Path(__file__).resolve().parents[3]/'丽兹素材库'
FONT=ImageFont.truetype('C:/Windows/Fonts/consola.ttf',14)

def component(cid,n,label,roi,material,approximate_polygon=None,*,seed=None,write_preview=True,physical_bounds_polygon=None):
    roi=tuple(map(int,roi));x0,y0,x1,y1=roi
    image=np.array(Image.open(LIB/'.cache/frames'/cid/f'frame_{n:06d}.png').convert('RGB'))
    im=image[y0:y1,x0:x1].copy();R,G,B=im[...,0].astype(float),im[...,1].astype(float),im[...,2].astype(float);V=np.maximum.reduce([R,G,B]);h,w=R.shape
    gc=np.full((h,w),cv2.GC_PR_BGD,np.uint8)
    if approximate_polygon is not None:cv2.fillPoly(gc,[np.asarray(approximate_polygon,np.int32)-[x0,y0]],cv2.GC_PR_FGD)
    else:gc[2:-2,2:-2]=cv2.GC_PR_FGD
    if material in ('protected_face','protected_skin'):
        training=(R>105)&(R>G+12)&(R>B+12)&(G>B-5)&((R-G)>.85*np.maximum(G-B,0))
        background=((B>R-2)&(B>G+6)) | (V<45)
        if material=='protected_skin':
            # The user-identified hand/knee ROI must still reject the warm
            # white cloth next to it; skin highlight warmth is much stronger.
            training &= (R>G+30)&(R>B+35)
            background |= (V>170)&((R-G)<26)
    elif material=='gloves':
        training=(V<145)&(R>B-7)&(R>G+5)&(B>G-12)
        background=(B>R+13)|(V>185)
    elif material in ('brown_boot','navy_boot'):
        training=(V<120)&((V-np.minimum.reduce([R,G,B]))>8)
        background=V>180
    elif material=='cuffs':
        training=(V>155)&(B>G+7)&(R>G-5)&((V-np.minimum.reduce([R,G,B]))>8)
        background=(V<85)|(R>B+15)
    elif material=='jacket':
        training=(B>R+10)&(B>G+20)&(V<165)
        background=(V>190)|(R>B+12)
    else:raise ValueError('Known ROI method is not configured for '+material)
    gc[background]=cv2.GC_BGD
    count,labels,stats,centres=cv2.connectedComponentsWithStats(training.astype('uint8'),8)
    if seed is None:
        expected=np.array([w/2,h/2])
        if approximate_polygon is not None:expected=np.mean(np.asarray(approximate_polygon,float),axis=0)-[x0,y0]
        choices=[(float(np.linalg.norm(centres[k]-expected)),k) for k in range(1,count) if stats[k,cv2.CC_STAT_AREA]>=5]
        if not choices:return []
        chosen=min(choices)[1];dist=cv2.distanceTransform((labels==chosen).astype('uint8'),cv2.DIST_L2,5);sy,sx=np.unravel_index(dist.argmax(),dist.shape);seed=(int(sx+x0),int(sy+y0))
    else:sx,sy=seed[0]-x0,seed[1]-y0;chosen=int(labels[sy,sx])
    if chosen:
        gc[labels==chosen]=cv2.GC_FGD
    if material in ('protected_face','protected_skin'):
        # Separate ear/neck/shadow components have the same required original
        # RGB treatment, but are retained as distinct visible instances later.
        gc[training]=cv2.GC_FGD
    cv2.circle(gc,(int(sx),int(sy)),1,cv2.GC_FGD,-1)
    if physical_bounds_polygon is not None:
        physical=np.zeros((h,w),np.uint8)
        cv2.fillPoly(physical,[np.asarray(physical_bounds_polygon,np.int32)-[x0,y0]],1)
        gc[physical==0]=cv2.GC_BGD
        training &= physical.astype(bool)
    gc[:2]=cv2.GC_BGD;gc[-2:]=cv2.GC_BGD;gc[:,:2]=cv2.GC_BGD;gc[:,-2:]=cv2.GC_BGD
    cv2.grabCut(cv2.cvtColor(im,cv2.COLOR_RGB2BGR),gc,None,np.zeros((1,65)),np.zeros((1,65)),5,cv2.GC_INIT_WITH_MASK)
    selected=((gc==cv2.GC_FGD)|(gc==cv2.GC_PR_FGD)).astype('uint8')
    cc,classes=cv2.connectedComponents(selected)
    keep=set(int(v) for v in np.unique(classes[training])) if material.startswith('protected_') else {int(classes[int(sy),int(sx)])}
    selected=np.isin(classes,list(keep-{0})).astype('uint8')
    contours,_=cv2.findContours(selected,cv2.RETR_EXTERNAL,cv2.CHAIN_APPROX_NONE)
    polys=[(cv2.approxPolyDP(c,.45,True).reshape(-1,2)+[x0,y0]).tolist() for c in contours if cv2.contourArea(c)>3]
    polys.sort(key=lambda p:cv2.contourArea(np.asarray(p,np.float32)),reverse=True)
    out=LIB/'.cache/统一校色/material_refinement'/cid;out.mkdir(parents=True,exist_ok=True)
    record={'frame':n,'region':label,'material':material,'human_identified_source_ROI':list(roi),'local_training_seed':list(seed),'polygons':polys,'status':'requires_actual_visual_boundary_review'}
    (out/f'{n:03}_{label}.json').write_text(json.dumps(record,indent=2),encoding='utf-8')
    if write_preview:
        before=Image.fromarray(im).resize((w*3,h*3));after=before.copy();d=ImageDraw.Draw(after)
        for poly in polys:
            ps=[((x-x0)*3,(y-y0)*3) for x,y in poly];d.line(ps+[ps[0]],fill='red',width=2)
        d.ellipse(((sx)*3-3,(sy)*3-3,(sx)*3+3,(sy)*3+3),fill='cyan')
        pair=Image.new('RGB',(w*6+10,h*3+30),'white');pair.paste(before,(0,30));pair.paste(after,(w*3+10,30));ImageDraw.Draw(pair).text((3,4),f'{cid} #{n} {label}: source / local assisted contour',font=FONT,fill='black');pair.save(out/f'{n:03}_{label}.png')
    return polys

if __name__=='__main__':
    component('LZ005',30,'foreground_glove',(266,334,344,457),'gloves',seed=(303,383))
    component('LZ005',91,'foreground_glove',(694,337,773,464),'gloves',seed=(739,393))
    component('LZ010',60,'face_neck',(527,123,621,204),'protected_face',seed=(564,150))
    component('LZ010',60,'foreground_glove',(510,333,625,456),'gloves',seed=(564,395))
    component('LZ010',60,'foreground_fingers',(510,392,599,462),'protected_skin',seed=(552,422))
