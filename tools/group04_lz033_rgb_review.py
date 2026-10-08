"""LZ033 candidate review only; never sets acceptance."""
from pathlib import Path
import sys,json,hashlib,argparse
import numpy as np
from PIL import Image,ImageDraw,ImageFont,ImageOps
from build_colour_review import boxes
ap=argparse.ArgumentParser();ap.add_argument('--draft',action='store_true');ap.add_argument('--tag',default='v1');args=ap.parse_args()
L=Path('丽兹素材库').resolve();T=L/'统一校色/v1';src=L/'人物透明序列/LZ033';new=(T/'.cache/drafts' if args.draft else T)/'人物透明序列/LZ033';meta=json.loads((new/'metadata.json').read_text(encoding='utf8'));dest=L/'.cache/group04_LZ033'/('draft_review_'+args.tag if args.draft else 'full_review_'+args.tag);dest.mkdir(parents=True,exist_ok=True)
sha=lambda p:hashlib.sha256(Path(p).read_bytes()).hexdigest()
font=ImageFont.truetype('C:/Windows/Fonts/arial.ttf',17);heights={'whole':620,'head':350,'upper':400,'lower':470};pages=[];pairs=[]
def flatten(im):
 bg=Image.new('RGB',im.size,(240,240,246));bg.paste(im,mask=im.getchannel('A'));return bg
for view in heights:
 cards=[]
 for r in meta['frames']:
  n=r['frame'];p=src/f'frame_{n:06}.png';q=new/f'frame_{n:06}.png';a=Image.open(p).convert('RGBA');b=Image.open(q).convert('RGBA');assert a.getchannel('A').tobytes()==b.getchannel('A').tobytes();box=boxes(T,'LZ033',n,a,meta['fixed_crop_bbox'],False)[view];h=heights[view];card=Image.new('RGB',(1040,h+32),'white');dr=ImageDraw.Draw(card);dr.text((4,5),f'LZ033 {n:03} {view}: original | corrected RGB',font=font,fill='black')
  for i,im in enumerate([a,b]):
   crop=flatten(im.crop(box));crop=ImageOps.contain(crop,(514,h),Image.Resampling.LANCZOS);card.paste(crop,(i*520+(514-crop.width)//2,32+(h-crop.height)//2))
  cards.append((n,card));pairs.append({'frame':n,'view':view,'original':sha(p),'corrected':sha(q),'crop':box})
 for i in range(0,len(cards),4):
  sheet=Image.new('RGB',(2080,(heights[view]+32)*2),'white')
  for j,(_,card) in enumerate(cards[i:i+4]):sheet.paste(card,((j%2)*1040,(j//2)*(heights[view]+32)))
  p=dest/view/f'page_{i//4+1:03}.png';p.parent.mkdir(exist_ok=True);sheet.save(p);pages.append({'view':view,'path':str(p),'sha256':sha(p),'frames':[n for n,_ in cards[i:i+4]]})
(dest/'manifest.json').write_text(json.dumps({'id':'LZ033','status':'rendered_pending_actual_review','sample_metadata_sha256':sha(new/'metadata.json'),'config_sha256':meta['config_sha256'],'pages':pages,'pairs':pairs},ensure_ascii=False,indent=2),encoding='utf8');print(dest,len(pages))
