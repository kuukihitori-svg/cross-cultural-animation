from pathlib import Path
from PIL import Image,ImageDraw,ImageFont
import json,sys,numpy as np
lib=Path('丽兹素材库');cid=sys.argv[1];draft=Path(sys.argv[2]);font=ImageFont.truetype('C:/Windows/Fonts/arial.ttf',20);rows=json.loads((draft/'manifest.json').read_text(encoding='utf8'))['frames']
for row in rows:
 n=row['frame'];name=f'frame_{n:06d}.png';a=Image.open(lib/'人物透明序列'/cid/name).convert('RGBA');z=Image.open(draft/name).convert('RGBA');alpha=np.array(a)[...,3];y,x=np.where(alpha>45);b=[max(0,int(x.min())-14),max(0,int(y.min())-14),min(a.width,int(x.max())+15),min(a.height,int(y.max())+15)];h=b[3]-b[1];boxes={'whole':b,'head':[b[0],b[1],b[2],int(b[1]+h*.34)],'upper':[b[0],int(b[1]+h*.26),b[2],int(b[1]+h*.64)],'lower':[b[0],int(b[1]+h*.53),b[2],b[3]]}
 for role,box in boxes.items():
  raw=a.crop(box);new=z.crop(box);scale=min(2.5,900/raw.width);sz=(round(raw.width*scale),round(raw.height*scale));yy,xx=np.indices((sz[1],sz[0]));c=np.where(((xx//18+yy//18)%2)[...,None],np.array([229,229,229]),np.array([252,252,252])).astype('uint8');checker=Image.fromarray(c).convert('RGBA');left=Image.alpha_composite(checker,raw.resize(sz,Image.Resampling.NEAREST));right=Image.alpha_composite(checker,new.resize(sz,Image.Resampling.NEAREST));p=Image.new('RGB',(sz[0]*2,sz[1]+34),(255,255,255));p.paste(left,(0,34));p.paste(right,(sz[0],34));ImageDraw.Draw(p).text((3,5),f'{cid} #{n} original RGBA / candidate RGB only [{role}]',font=font,fill='black');out=draft/'actual_views'/f'{role}_{n:03d}.png';out.parent.mkdir(parents=True,exist_ok=True);p.save(out)
print(draft/'actual_views')
