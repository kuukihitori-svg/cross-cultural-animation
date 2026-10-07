from pathlib import Path
from PIL import Image,ImageDraw,ImageFont
lib=Path('丽兹素材库').resolve();out=lib/'.cache/016_source_upper_grids';font=ImageFont.truetype('C:/Windows/Fonts/arial.ttf',14)
for n,box,label in [(1,(138,190,241,335),'left_curls'),(1,(286,190,395,335),'right_curls'),(61,(283,205,413,309),'left_curls')]:
    a=Image.open(lib/'.cache/frames/LZ016'/f'frame_{n:06d}.png').convert('RGB').crop(box);s=5;im=a.resize((a.width*s,a.height*s),Image.Resampling.NEAREST);d=ImageDraw.Draw(im)
    for x in range((box[0]//5+1)*5,box[2],5):d.line(((x-box[0])*s,0,(x-box[0])*s,im.height),fill=(90,160,140));d.text(((x-box[0])*s+1,1),str(x),font=font,fill='black')
    for y in range((box[1]//5+1)*5,box[3],5):d.line((0,(y-box[1])*s,im.width,(y-box[1])*s),fill=(90,160,140));d.text((0,(y-box[1])*s+1),str(y),font=font,fill='black')
    q=out/f'{label}_{n:03d}.png';im.save(q);print(q)
