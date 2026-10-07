from pathlib import Path
import numpy as np
from PIL import Image,ImageDraw
L=Path('丽兹素材库');O=L/'.cache/统一校色/020_true_source_views';O.mkdir(exist_ok=True)
for n in [1,12,24,36,48,60,73,84,97]:
 rgb=Image.open(L/f'.cache/frames/LZ020/frame_{n:06}.png').convert('RGB');alpha=np.array(Image.open(L/f'.cache/alpha/LZ020/frame_{n:06}.png'));yy,xx=np.where(alpha>140);box=(max(0,int(xx.min()-5)),max(0,int(yy.min()-5)),min(rgb.width,int(xx.max()+6)),min(rgb.height,int(yy.max()+6)));im=rgb.crop(box).resize(((box[2]-box[0])*2,(box[3]-box[1])*2),Image.Resampling.NEAREST);d=ImageDraw.Draw(im)
 for x in range((box[0]+19)//20*20,box[2],20):d.line(((x-box[0])*2,0,(x-box[0])*2,im.height),fill=(20,150,160));d.text(((x-box[0])*2+1,0),str(x),fill='red')
 for y in range((box[1]+19)//20*20,box[3],20):d.line((0,(y-box[1])*2,im.width,(y-box[1])*2),fill=(20,150,160));d.text((1,(y-box[1])*2+1),str(y),fill='red')
 im.save(O/f'{n:03}.png');print(n,box)
