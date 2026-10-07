"""Propose finer source contours inside explicitly annotated local regions.

This is an annotation aid, not an approval engine. It reads original pixels,
uses only the selected named region's small source envelope, writes candidate
polygons, and never changes media or declares them visually reviewed. Large
pose/topology changes still require explicit local region corrections.
"""
from __future__ import annotations
import argparse
from pathlib import Path
import math
import cv2
import numpy as np
from PIL import Image
from build_colour_library import read,write,sha
from colour_full_masks import _interpolated_polygons


def proposal(rgb,alpha,polygons,role,name,skin_bottom=None,limits=None):
    points=np.concatenate(polygons);h,w=alpha.shape
    padding=22 if role=='protected_face' else 18 if role=='protected_skin' else 23 if role in ('gloves','cuffs','jacket') else 15
    lo=np.floor(points.min(0)).astype(int)-padding;hi=np.ceil(points.max(0)).astype(int)+padding+1
    x0,y0=max(0,int(lo[0])),max(0,int(lo[1]));x1,y1=min(w,int(hi[0])),min(h,int(hi[1]))
    if role.endswith('_boot') and skin_bottom is not None:y0=max(y0,int(skin_bottom)-18)
    if x1<=x0 or y1<=y0:return [],{'status':'empty_roi'}
    pic=rgb[y0:y1,x0:x1]; hsv=cv2.cvtColor(pic,cv2.COLOR_RGB2HSV);hh,ss,vv=[hsv[...,i] for i in range(3)]
    rr,gg,bb=[pic[...,i].astype(float) for i in range(3)]
    # Skin remains warm in both red and magenta shadow frames. Requiring
    # G > B would cut out genuine dark knee shadows during source hue changes.
    warm=(rr-bb>9)&(rr-gg>8)&(vv>65)
    if role in ('protected_face','protected_skin','protected_gold'):
        chosen=warm
        if role=='protected_gold':chosen &= vv>100
    elif role=='protected_white_bow' or role=='cuffs':chosen=(vv>120)&(ss<93)&~warm
    elif role=='jacket':chosen=(hh>105)&(hh<179)&(ss>25)&(vv<157)&(bb-gg>6)&~warm
    elif role=='gloves':chosen=(vv<143)&(ss>22)
    elif role.endswith('_boot'):chosen=(vv<137)&(ss>20)
    elif role.startswith('hair_'):chosen=(bb-gg>4)&(hh>88)&(hh<178)&(vv>95)&~warm
    else:return [np.asarray(p,np.float32) for p in polygons],{'status':'manual_geometry_retained'}
    chosen &= alpha[y0:y1,x0:x1]>.15
    if limits:
        source_y=np.arange(y0,y1)[:,None]
        if 'min_y' in limits:chosen &= source_y>=limits['min_y']
        if 'max_y' in limits:chosen &= source_y<=limits['max_y']
    # A source seam may split skin highlights or dark material. Close only a
    # one-pixel gap; do not use a large dilation or reconstruct absent pixels.
    chosen=cv2.morphologyEx(chosen.astype(np.uint8),cv2.MORPH_CLOSE,np.ones((3,3),np.uint8))
    core=cv2.morphologyEx(chosen,cv2.MORPH_OPEN,np.ones((3,3),np.uint8))
    num,labels,stats,centres=cv2.connectedComponentsWithStats(core,8)
    expected=points.mean(0)-[x0,y0]; candidates=[]
    for i in range(1,num):
        area=stats[i,cv2.CC_STAT_AREA]
        if area<4:continue
        distance=float(np.linalg.norm(centres[i]-expected))
        # A nearby actual region beats an unrelated large object at the edge.
        score=float(area)/((distance+12)**1.3)
        candidates.append((score,i))
    if not candidates:return [],{'status':'no_source_component','roi':[x0,y0,x1,y1]}
    selected=max(candidates)[1]
    # Restore only the immediate source boundary around the robust core. Do
    # not flood through a one-pixel seam into an adjoining pleat or hair lock.
    mask=cv2.dilate((labels==selected).astype(np.uint8),np.ones((3,3),np.uint8)) & chosen
    contours,_=cv2.findContours(mask,cv2.RETR_EXTERNAL,cv2.CHAIN_APPROX_SIMPLE)
    contour=max(contours,key=cv2.contourArea).reshape(-1,2).astype(np.float32)+[x0,y0]
    if len(contour)<3:return [],{'status':'degenerate_source_component'}
    return [contour],{'status':'source_local_component_candidate','roi':[x0,y0,x1,y1],
        'component_area':int(stats[selected,cv2.CC_STAT_AREA]),'source_colour_gate_inside_named_roi':True}


def contiguous(numbers):
    runs=[]
    for n in numbers:
        if runs and runs[-1][1]+1==n:runs[-1][1]=n
        else:runs.append([n,n])
    return runs


def refine(library,cid,numbers=None,roles=None):
    target=library/'统一校色/v1';path=target/'材质标注'/f'{cid}.json'
    backup=target/'.cache/annotation_bases'/f'{cid}.json'
    backup.parent.mkdir(parents=True,exist_ok=True)
    if not backup.exists():backup.write_bytes(path.read_bytes())
    cfg=read(path);basecfg=read(backup);base=basecfg['clips'][cid];clip=cfg['clips'][cid]
    meta=read(library/'人物透明序列'/cid/'metadata.json');count=meta['frame_count'];transform=meta['transform']
    if numbers is None:numbers=list(range(1,count+1))
    else:numbers=sorted(set(numbers))
    selected={name:r for name,r in base['regions'].items() if (roles is None or r['material'] in roles) and r['material'] not in ('skirt','skirt_inner','protected_other','protected_eyes')}
    replacements={name:{} for name in selected};diags=[];gold_regions={};rim_regions={}
    for n in numbers:
        sp=library/'.cache/frames'/cid/f'frame_{n:06d}.png'
        rgb=np.asarray(Image.open(sp).convert('RGB'));fulla=np.asarray(Image.open(library/'人物透明序列'/cid/f'frame_{n:06d}.png').getchannel('A'))/255.
        yy,xx=np.indices(rgb.shape[:2],np.float32);s=transform['scale'];tx,ty=transform['translation']
        alpha=cv2.remap(fulla.astype(np.float32),xx*s+tx,yy*s+ty,cv2.INTER_LINEAR,borderMode=cv2.BORDER_CONSTANT)
        frame_diag={'frame':n,'original_source_frame_sha256':sha(sp),'regions':{}};skin_bottom={}
        order=sorted(selected,key=lambda k:selected[k]['material'] not in ('protected_face','protected_skin'))
        for name in order:
            region=selected[name];active=any(lo<=n<=hi for lo,hi in region.get('active_ranges',[[1,count]]))
            if not active:continue
            if name=='gold_buttons':continue
            override=clip.get('manual_region_overrides',{}).get(name)
            if override:
                p,_,__,___=_interpolated_polygons(override,n)
                replacements[name][str(n)]=[q.tolist() for q in p]
                frame_diag['regions'][name]={'status':'manually_traced_source_outline','keyframes':sorted(map(int,override['keyframes']))}
                continue
            polys,_,__,___=_interpolated_polygons(region,n)
            role=region['material'];bottom=skin_bottom.get('right_knee' if role=='brown_boot' else 'left_knee')
            limits={};manual=clip.get('source_proposal_limits',{})
            if name=='jacket_body' and 'jacket_max_y_delta' in manual:
                limits['max_y']=max(p[:,1].max() for p in polys)+manual['jacket_max_y_delta']
            if name in ('right_knee','left_knee') and 'knee_top_deltas' in manual:
                keys=sorted(map(int,manual['knee_top_deltas']));lo=max((k for k in keys if k<=n),default=keys[0]);hi=min((k for k in keys if k>=n),default=keys[-1]);t=0 if hi==lo else (n-lo)/(hi-lo)
                delta=manual['knee_top_deltas'][str(lo)]*(1-t)+manual['knee_top_deltas'][str(hi)]*t
                limits['min_y']=min(p[:,1].min() for p in polys)+delta
            if name in manual.get('knee_bottom_deltas',{}):
                limits['max_y']=max(p[:,1].max() for p in polys)+manual['knee_bottom_deltas'][name]
            if role=='gloves' and manual.get('limit_glove_below_fingers'):
                limits['max_y']=max(p[:,1].max() for p in polys)+2
            proposal_polys,d=proposal(rgb,alpha,polys,role,name,bottom,limits)
            if proposal_polys:
                replacements[name][str(n)]=[p.tolist() for p in proposal_polys]
                if name in ('right_knee','left_knee'):skin_bottom[name]=max(float(p[:,1].max()) for p in proposal_polys)
            frame_diag['regions'][name]=d
        if clip.get('source_proposal_limits',{}).get('prefer_physical_cuffs_to_hair'):
            cuff=np.zeros(alpha.shape,np.uint8)
            for name,r in selected.items():
                if r['material']=='cuffs' and str(n) in replacements[name]:cv2.fillPoly(cuff,[np.rint(p).astype(np.int32) for p in replacements[name][str(n)]],1)
            cuff=cv2.dilate(cuff,np.ones((3,3),np.uint8))
            for name,r in selected.items():
                if not (r['material'].startswith('hair_') or r['material']=='gloves') or str(n) not in replacements[name]:continue
                support=np.zeros(alpha.shape,np.uint8);cv2.fillPoly(support,[np.rint(p).astype(np.int32) for p in replacements[name][str(n)]],1)
                support[cuff>0]=0;cs,_=cv2.findContours(support,cv2.RETR_EXTERNAL,cv2.CHAIN_APPROX_SIMPLE)
                if cs:
                    p=max(cs,key=cv2.contourArea).reshape(-1,2)
                    if len(p)>=3:replacements[name][str(n)]=[p.tolist()]
        # Detect small metallic details only inside these just-proposed coat
        # and cuff contours. A skirt stripe has no eligibility in this search.
        metal_domain=np.zeros(alpha.shape,np.uint8)
        for name,region in selected.items():
            if region['material'] in ('jacket','cuffs') and str(n) in replacements[name]:
                cv2.fillPoly(metal_domain,[np.rint(p).astype(np.int32) for p in replacements[name][str(n)]],1)
        rr,gg,bb=[rgb[...,i].astype(float) for i in range(3)]
        candidate=((rr-bb>7)&(gg-bb>4)&(rgb.max(-1)>100)&(metal_domain>0)&(alpha>.15)).astype(np.uint8)
        nc,ll,st,cc=cv2.connectedComponentsWithStats(candidate,8)
        for i in range(1,nc):
            if not 3<=st[i,cv2.CC_STAT_AREA]<=160:continue
            contours,_=cv2.findContours((ll==i).astype(np.uint8),cv2.RETR_EXTERNAL,cv2.CHAIN_APPROX_SIMPLE)
            p=max(contours,key=cv2.contourArea).reshape(-1,2)
            if len(p)<3:continue
            gold_regions[f'source_gold_{n:06d}_{i:02d}']={'material':'protected_gold','margin_source_px':1.,'flow_strength':0,
                'active_ranges':[[n,n]],'keyframes':{str(n):[p.tolist()]},'contour_source':'Actual small warm source detail inside local coat/cuff candidate; requires visual review.'}
        for name,region in selected.items():
            if region['material'] not in ('brown_boot','navy_boot') or str(n) not in replacements[name]:continue
            polys=replacements[name][str(n)];boot=np.zeros(alpha.shape,np.uint8)
            cv2.fillPoly(boot,[np.rint(p).astype(np.int32) for p in polys],1)
            yy=np.arange(alpha.shape[0])[:,None];top=min(np.asarray(p)[:,1].min() for p in polys)
            hsv=cv2.cvtColor(rgb,cv2.COLOR_RGB2HSV)
            rim=(cv2.dilate(boot,np.ones((5,5),np.uint8))>0)&(yy<top+8)&(yy>top-5)&(hsv[...,2]>187)&(hsv[...,1]<39)&(alpha>.1)
            contours,_=cv2.findContours(rim.astype(np.uint8),cv2.RETR_EXTERNAL,cv2.CHAIN_APPROX_SIMPLE)
            for i,c in enumerate(contours):
                p=c.reshape(-1,2)
                if len(p)<3:continue
                rim_regions[f'source_rim_{name}_{n:06d}_{i:02d}']={'material':'protected_other','margin_source_px':.5,'flow_strength':0,
                    'active_ranges':[[n,n]],'keyframes':{str(n):[p.tolist()]},'contour_source':'Bright neutral piping only in the actual boot top local band; pending visual review.'}
        diags.append(frame_diag)
        if n%30==0:print(cid,n,'source-local candidates',flush=True)
    for name in list(clip['regions']):
        if name=='gold_buttons' or name in ('right_eye','left_eye','right_boot_rim','left_boot_rim') or name.startswith(('source_gold_','source_rim_')):
            del clip['regions'][name]
    for name,keys in replacements.items():
        region=dict(selected[name]);region['keyframes']=keys
        if not keys:continue
        if len(numbers)==count:region['active_ranges']=contiguous(sorted(map(int,keys)))
        else:region['active_ranges']=[[min(map(int,keys)),max(map(int,keys))]]
        region['contour_source']='Local source component candidate, pending actual PNG review.'
        clip['regions'][name]=region
    for name,region in clip.get('manual_region_overrides',{}).items():
        clip['regions'][name]=region
    clip['regions'].update(gold_regions);clip['regions'].update(rim_regions)
    if clip.get('source_proposal_limits',{}).get('complete_rear_cloth_support'):
        x0,y0,x1,y1=meta['transform']['union_bbox'];skirts={}
        for n in numbers:
            p,_,__,___=_interpolated_polygons(base['regions']['visible_skirt'],n)
            top=min(q[:,1].min() for q in p);bottom=max(q[:,1].max() for q in p)+12
            skirts[str(n)]=[[[x0-10,float(top)],[x1+10,float(top)],[x1+10,float(bottom)],[x0-10,float(bottom)]]]
        clip['regions']['visible_skirt']['keyframes']=skirts
    clip['geometry_status']='source_local_contour_candidates_pending_visual_review'
    clip['contour_proposal_inputs']={'tool_sha256':sha(__file__),'original_candidate_config_sha256':sha(backup),
        'source_metadata_sha256':sha(library/'人物透明序列'/cid/'metadata.json'),'frames':numbers}
    clip['tone_anchor_frames']=[1,max(1,round(1+(count-1)*.25)),max(1,round(1+(count-1)*.5)),max(1,round(1+(count-1)*.75)),count]
    write(path,cfg);write(target/'.cache/annotation_diagnostics'/cid/'source_component_proposals.json',diags)
    print(cid,'candidate contours written; actual RGB review required',flush=True)


if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__);ap.add_argument('--library',type=Path,default=Path('丽兹素材库'));ap.add_argument('--ids',nargs='+',required=True);ap.add_argument('--frames',nargs='+',type=int);ap.add_argument('--roles',nargs='+');args=ap.parse_args();cv2.setNumThreads(2)
    for cid in args.ids:refine(args.library.resolve(),cid,args.frames,args.roles)
