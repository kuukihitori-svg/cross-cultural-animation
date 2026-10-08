"""LZ023 final button RGB review sheets; never marks acceptance."""
from pathlib import Path
import json, hashlib
import numpy as np
from PIL import Image, ImageDraw, ImageOps

L=Path('丽兹素材库').resolve(); T=L/'统一校色/v1'
D=L/'.cache/group04_LZ023/gold_boundary_v5_final'
O=D/'rgb_review'; O.mkdir(exist_ok=True)
source_meta=json.loads((L/'人物透明序列/LZ023/metadata.json').read_text(encoding='utf8'))
meta=json.loads((T/'人物透明序列/LZ023/metadata.json').read_text(encoding='utf8'))
assert meta['config_sha256']=='7b131b6b3b859a78b61934b535dbd3be798934ba717cebf492351afde0d178fb'
s=source_meta['transform']['scale']; tx,ty=source_meta['transform']['translation']
sha=lambda p:hashlib.sha256(Path(p).read_bytes()).hexdigest()
guide=json.loads((L/'.cache/group04_LZ023/gold_boundary_v5c/manifest.json').read_text(encoding='utf8'))
cards=[]; records=[]
for rec in guide['frames']:
 n=rec['frame']; fn=f'frame_{n:06}.png'
 pa=L/'人物透明序列/LZ023'/fn; pb=T/'人物透明序列/LZ023'/fn
 a=Image.open(pa).convert('RGBA'); b=Image.open(pb).convert('RGBA')
 old=np.array(Image.open(D/'full_v4_rgba'/fn)); new=np.array(b)
 assert np.array_equal(old[:,:,3],new[:,:,3])
 diff=np.any(old!=new,axis=2); ys,xs=np.where(diff)
 diffbox=[int(xs.min()),int(ys.min()),int(xs.max()+1),int(ys.max()+1)] if len(ys) else None
 box=rec['source_box']; box=(int(box[0]*s+tx),int(box[1]*s+ty),int(box[2]*s+tx+1),int(box[3]*s+ty+1))
 card=Image.new('RGB',(720,375),'white'); ImageDraw.Draw(card).text((3,3),f'LZ023 #{n} original | final RGB (v4 -> v5 changed {len(ys)} px)',fill='black')
 for i,im in enumerate([a,b]):
  crop=im.crop(box); bg=Image.new('RGB',crop.size,(240,240,246)); bg.paste(crop,mask=crop.getchannel('A'))
  scale=min(2.,350/bg.width,345/bg.height); bg=bg.resize((round(bg.width*scale),round(bg.height*scale)),Image.Resampling.LANCZOS)
  card.paste(bg,(i*360,25))
 cards.append(card); records.append({'frame':n,'source_rgba_sha256':sha(pa),'output_rgba_sha256':sha(pb),'v4_changed_pixels':len(ys),'v4_changed_bbox':diffbox,'crop':list(box)})
pages=[]
for start in range(0,121,6):
 page=Image.new('RGB',(1440,1125),'#dddddd')
 for i,card in enumerate(cards[start:start+6]):page.paste(card,((i%2)*720,(i//2)*375))
 p=O/f'page_{start//6+1:03}.png'; page.save(p); pages.append({'path':str(p),'sha256':sha(p),'frames':list(range(start+1,min(121,start+6)+1))})
(O/'manifest.json').write_text(json.dumps({'clip_id':'LZ023','status':'rendered_pending_actual_review','sample_metadata_sha256':sha(T/'人物透明序列/LZ023/metadata.json'),'frames':records,'pages':pages},ensure_ascii=False,indent=2)+'\n',encoding='utf8')
print(O,'21 pages',flush=True)
