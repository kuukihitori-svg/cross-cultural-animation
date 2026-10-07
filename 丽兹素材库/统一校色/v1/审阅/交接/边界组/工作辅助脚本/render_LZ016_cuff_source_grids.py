from pathlib import Path
import json
from PIL import Image,ImageDraw,ImageFont
lib=Path('丽兹素材库').resolve();s=json.loads((lib/'.cache/sam2-local/owned016_independent_upper_specs.json').read_text(encoding='utf8'));out=lib/'.cache/016_source_upper_grids';font=ImageFont.truetype('C:/Windows/Fonts/arial.ttf',12)
for row in s['clips'][0]['seeds']:
    if row['object_id'] not in (4,5):continue
    n=row['frame'];box=[row['box'][0]-5,row['box'][1]-5,row['box'][2]+5,row['box'][3]+5];a=Image.open(lib/'.cache/frames/LZ016'/f'frame_{n:06d}.png').convert('RGB').crop(box);k=8;im=a.resize((a.width*k,a.height*k),Image.Resampling.NEAREST);d=ImageDraw.Draw(im)
    for x in range((box[0]//5+1)*5,box[2],5):d.line(((x-box[0])*k,0,(x-box[0])*k,im.height),fill=(70,155,135));d.text(((x-box[0])*k+1,1),str(x),font=font,fill='black')
    for y in range((box[1]//5+1)*5,box[3],5):d.line((0,(y-box[1])*k,im.width,(y-box[1])*k),fill=(70,155,135));d.text((0,(y-box[1])*k+1),str(y),font=font,fill='black')
    q=out/f'cf{row["object_id"]}_{n:03d}.png';im.save(q)
print('12 independent source cuff grids rendered, pending actual geometry annotation')
