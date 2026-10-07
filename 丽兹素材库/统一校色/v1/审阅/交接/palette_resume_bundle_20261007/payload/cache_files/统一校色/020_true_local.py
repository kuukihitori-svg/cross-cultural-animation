from pathlib import Path
import numpy as np
from PIL import Image,ImageDraw
L=Path('丽兹素材库');O=L/'.cache/统一校色/020_true_source_views';B={1:(735,70,1065,480),12:(665,80,1028,482),24:(470,75,825,480),36:(217,75,580,482),48:(88,70,425,481),60:(254,81,640,483),73:(560,70,878,486),84:(745,70,1103,480),97:(735,70,1065,480)}
for n,bb in B.items():
 for v,box in [('head',(bb[0],bb[1],bb[2],223)),('arms',(bb[0],197,bb[2],bb[3])),('legs',(bb[0],535,bb[2],834))]:
  im=Image.open(L/f'.cache/frames/LZ020/frame_{n:06}.png').convert('RGB').crop(box).resize(((box[2]-box[0])*3,(box[3]-box[1])*3),Image.Resampling.NEAREST);d=ImageDraw.Draw(im)
  for x in range((box[0]+9)//10*10,box[2],10):d.line(((x-box[0])*3,0,(x-box[0])*3,im.height),fill=(20,150,160));d.text(((x-box[0])*3+1,0),str(x),fill='red')
  for y in range((box[1]+9)//10*10,box[3],10):d.line((0,(y-box[1])*3,im.width,(y-box[1])*3),fill=(20,150,160));d.text((1,(y-box[1])*3+1),str(y),fill='red')
  im.save(O/f'{n:03}_{v}.png')
