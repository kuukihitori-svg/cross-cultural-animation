from pathlib import Path
from PIL import Image,ImageDraw,ImageFont
L=Path('丽兹素材库');dest=L/'.cache/sam2-local/prompts/LZ030/actual_native_grids';dest.mkdir(exist_ok=True)
font=ImageFont.truetype('C:/Windows/Fonts/arial.ttf',12)
for n in [1,30,60,91,121]:
 im=Image.open(L/f'.cache/frames/LZ030/frame_{n:06}.png').convert('RGB')
 for v,b,z,step in [('head',(495,40,778,300),4,10),('upper',(495,120,825,440),4,10),('lower',(535,470,742,700),4,10)]:
  p=im.crop(b).resize(((b[2]-b[0])*z,(b[3]-b[1])*z),Image.Resampling.NEAREST);d=ImageDraw.Draw(p)
  for x in range((b[0]//step+1)*step,b[2],step):
   xx=(x-b[0])*z;d.line((xx,0,xx,p.height),fill=(75,145,140));d.text((xx+1,1),str(x),font=font,fill='white')
  for y in range((b[1]//step+1)*step,b[3],step):
   yy=(y-b[1])*z;d.line((0,yy,p.width,yy),fill=(75,145,140));d.text((1,yy+1),str(y),font=font,fill='white')
  p.save(dest/f'{n:03}_{v}.png')
print(dest)
