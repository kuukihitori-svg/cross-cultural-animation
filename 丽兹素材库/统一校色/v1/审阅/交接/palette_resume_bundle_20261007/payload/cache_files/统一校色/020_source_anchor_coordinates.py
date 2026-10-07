from pathlib import Path
import cv2,numpy as np,json
from PIL import Image,ImageDraw
L=Path('丽兹素材库');O=L/'.cache/统一校色/020_true_source_views';rec=[]
for n in [1,12,24,36,48,60,73,84,97]:
 rgb=np.array(Image.open(L/f'.cache/frames/LZ020/frame_{n:06}.png').convert('RGB'));a=np.array(Image.open(L/f'.cache/alpha/LZ020/frame_{n:06}.png'));r,g,b=[rgb[...,i].astype(float) for i in range(3)];yy=np.arange(a.shape[0])[:,None];m=(r>110)&(r>g+15)&(r>b+23)&(a>30)&(yy>112)&(yy<194);K,C,st,cent=cv2.connectedComponentsWithStats(m.astype(np.uint8));inds=sorted(range(1,K),key=lambda k:st[k,4],reverse=True)[:4];print(n,[{'bbox':st[k,:4].tolist(),'area':int(st[k,4]),'centre':cent[k].round(2).tolist()} for k in inds]);k=inds[0];x,y,w,h=map(int,st[k,:4]);box=(x-15,y-20,x+w+15,min(220,y+h+23));crop=rgb[box[1]:box[3],box[0]:box[2]];im=Image.fromarray(crop).resize((crop.shape[1]*7,crop.shape[0]*7),Image.Resampling.NEAREST);d=ImageDraw.Draw(im)
 for xx in range((box[0]+4)//5*5,box[2],5):d.line(((xx-box[0])*7,0,(xx-box[0])*7,im.height),fill=(20,150,160));d.text(((xx-box[0])*7+1,0),str(xx),fill='red')
 for yy in range((box[1]+4)//5*5,box[3],5):d.line((0,(yy-box[1])*7,im.width,(yy-box[1])*7),fill=(20,150,160));d.text((1,(yy-box[1])*7+1),str(yy),fill='red')
 im.save(O/f'{n:03}_face_precision.png');rec.append({'frame':n,'head_warm_component_bbox':[x,y,w,h],'source_crop':list(box)})
(O/'head_component_coordinates.json').write_text(json.dumps(rec,indent=2)+'\n',encoding='utf8')
