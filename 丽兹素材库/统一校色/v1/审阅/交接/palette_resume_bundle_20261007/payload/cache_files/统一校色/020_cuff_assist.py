from pathlib import Path
import sys,json,numpy as np,cv2
from PIL import Image,ImageDraw
sys.path.insert(0,str(Path(__file__).resolve().parent));from known_material_components import component
L=Path('丽兹素材库');I=L/'.cache/sam2-local/prompts/LZ020/image_10df3613e1cd';O=L/'.cache/统一校色/020_cuff_assist';O.mkdir(parents=True,exist_ok=True)
R={1:[(780,328,846,387,(808,349)),(968,328,1030,387,(996,349))],12:[(705,318,780,385,(742,348)),(920,323,986,391,(948,354))],24:[(592,326,657,390,(620,351))],36:[(371,327,442,390,(401,353))],48:[(127,326,194,389,(155,354)),(324,324,394,390,(360,355))],60:[(378,331,446,395,(411,359)),(485,328,557,398,(521,353))],73:[(684,328,759,397,(717,359))],84:[(794,329,864,394,(831,355)),(980,315,1052,391,(1022,346))],97:[(780,328,846,387,(808,349)),(968,328,1030,387,(996,349))]}
records=[]
for n,parts in R.items():
 shape=np.array(Image.open(L/f'.cache/alpha/LZ020/frame_{n:06}.png')).shape;mask=np.zeros(shape,np.uint8)
 for k,(x0,y0,x1,y1,seed) in enumerate(parts):
  ps=component('LZ020',n,f'cf_assist_{k}',(x0,y0,x1,y1),'cuffs',seed=seed,write_preview=True)
  if ps:cv2.fillPoly(mask,[np.asarray(p,np.int32) for p in ps],255)
  rgb=Image.open(L/f'.cache/frames/LZ020/frame_{n:06}.png').convert('RGB');b=(x0,y0,x1,y1);im=rgb.crop(b).resize(((x1-x0)*7,(y1-y0)*7),Image.Resampling.NEAREST);d=ImageDraw.Draw(im)
  for x in range((x0+4)//5*5,x1,5):d.line(((x-x0)*7,0,(x-x0)*7,im.height),fill=(20,150,160));d.text(((x-x0)*7+1,0),str(x),fill='red')
  for y in range((y0+4)//5*5,y1,5):d.line((0,(y-y0)*7,im.width,(y-y0)*7),fill=(20,150,160));d.text((1,(y-y0)*7+1),str(y),fill='red')
  im.save(O/f'{n:03}_{k}_original_grid.png');records.append({'frame':n,'instance':k,'roi':list(b),'seed':list(seed),'polygons':ps})
 Image.fromarray(mask).save(O/f'{n:06}_cuffs.png')
(O/'candidate.json').write_text(json.dumps(records,indent=2)+'\n',encoding='utf8');print(O)
