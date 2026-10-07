from pathlib import Path
from PIL import Image,ImageDraw,ImageFont
import numpy as np
lib=Path('丽兹素材库').resolve();out=lib/'.cache/016_source_upper_grids';out.mkdir(exist_ok=True);font=ImageFont.truetype('C:/Windows/Fonts/arial.ttf',16)
for n in (1,31,61,75,91,121):
    a=Image.open(lib/'.cache/frames/LZ016'/f'frame_{n:06d}.png').convert('RGB');b=(0,75,900,495);im=a.crop(b).resize((1800,840),Image.Resampling.NEAREST);d=ImageDraw.Draw(im)
    for x in range(0,900,25):d.line(((x-b[0])*2,0,(x-b[0])*2,840),fill=(60,170,160),width=1);d.text(((x-b[0])*2+1,1),str(x),font=font,fill='black')
    for y in range(75,495,25):d.line((0,(y-b[1])*2,1800,(y-b[1])*2),fill=(60,170,160),width=1);d.text((0,(y-b[1])*2+1),str(y),font=font,fill='black')
    p=out/f'upper_{n:03d}.png';im.save(p);print(p)
