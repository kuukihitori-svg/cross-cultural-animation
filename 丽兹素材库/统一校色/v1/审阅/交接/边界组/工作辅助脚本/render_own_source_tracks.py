"""Own source-only exact seed derivative and ROI review pages."""
from pathlib import Path
import argparse,json,hashlib,copy,numpy as np
from PIL import Image,ImageDraw,ImageFont
ap=argparse.ArgumentParser();ap.add_argument('prompts');ap.add_argument('kind');args=ap.parse_args();lib=Path('丽兹素材库').resolve();sha=lambda p:hashlib.sha256(Path(p).read_bytes()).hexdigest();pr=Path(args.prompts).resolve();pd=json.loads(pr.read_text(encoding='utf8'));cid=pd['clip_id'];raw=lib/f'.cache/sam2-local/tracks/{cid}/000001_000121_{sha(pr)[:12]}';md=json.loads((raw/'manifest.json').read_text(encoding='utf8'));assert md['status']=='candidate_masks_only_pending_actual_inspection';out=raw.with_name(raw.name+'_manual_seed_exact');out.mkdir(exist_ok=True);seeds={(x['frame'],o['object_id']):x for o in pd['objects'] for x in o['prompts']};changed=[]
for x in md['candidates']:
 original=lib/x['path'];assert sha(original)==x['sha256'];p=out/x['direction']/f"object_{x['object_id']}"/f"frame_{x['frame']:06d}.png";p.parent.mkdir(parents=True,exist_ok=True);replacement=seeds.get((x['frame'],x['object_id']));oldhash=x['sha256']
 if replacement:
  seed=Path(replacement['mask_path']);assert sha(seed)==replacement['sha256'];p.write_bytes(seed.read_bytes());changed.append({'direction':x['direction'],'frame':x['frame'],'object_id':x['object_id'],'old_sha256':oldhash,'new_sha256':sha(p),'different_source_pixels':int(np.count_nonzero(np.array(Image.open(original))!=np.array(Image.open(p))))})
 else:p.write_bytes(original.read_bytes())
 x.update(path=str(p.relative_to(lib)),sha256=sha(p),source_pixels=int((np.array(Image.open(p))>127).sum()))
md.update(status='source_exact_seed_tracking_candidates_pending_actual_inspection',raw_tracking_manifest_sha256=sha(raw/'manifest.json'),exact_seed_replacements=changed);(out/'manifest.json').write_text(json.dumps(md,ensure_ascii=False,indent=2)+'\n',encoding='utf8');ins=out/'inspection'/args.kind;ins.mkdir(parents=True,exist_ok=True);entries={(e['frame'],e['object_id']):e for e in md['candidates'] if e['direction']=='forward'};font=ImageFont.truetype('C:/Windows/Fonts/arial.ttf',16);cards=[];bindings=[]
for n in range(1,122):
 src=lib/f'.cache/frames/{cid}/frame_{n:06d}.png';rgb=np.array(Image.open(src).convert('RGB'));mask=np.zeros(rgb.shape[:2],bool);mb=[]
 for o in pd['objects']:
  e=entries[n,o['object_id']];p=lib/e['path'];assert sha(p)==e['sha256'];mask|=np.array(Image.open(p))>127;mb.append({'object_id':o['object_id'],'sha256':e['sha256']})
 yy,xx=np.where(mask)
 if len(xx):b=[max(0,int(xx.min())-30),max(0,int(yy.min())-30),min(rgb.shape[1],int(xx.max())+31),min(rgb.shape[0],int(yy.max())+31)]
 else:b=[0,0,rgb.shape[1],rgb.shape[0]]
 o=rgb.copy();o[mask]=(o[mask]*.55+np.array([20,230,130])*.45).astype(np.uint8);a=Image.fromarray(rgb).crop(b);ov=Image.fromarray(o).crop(b);scale=min(440/a.width,360/a.height);sz=(round(a.width*scale),round(a.height*scale));card=Image.new('RGB',(896,390),'white');ImageDraw.Draw(card).text((3,3),f'{cid} #{n} SOURCE / {args.kind} candidate',font=font,fill='black');card.paste(a.resize(sz,Image.Resampling.NEAREST),((443-sz[0])//2,30));card.paste(ov.resize(sz,Image.Resampling.NEAREST),(453+(443-sz[0])//2,30));cards.append((n,card));bindings.append({'frame':n,'source_sha256':sha(src),'masks':mb,'crop':b})
 if n in [1,31,49,50,53,61,75,85,91,121]:
  pp=ins/'details'/f'{n:03d}.png';pp.parent.mkdir(exist_ok=True);card.resize((1792,780),Image.Resampling.NEAREST).save(pp)
pages=[]
for first in range(0,len(cards),6):
 im=Image.new('RGB',(1792,1170),'white')
 for j,(n,card) in enumerate(cards[first:first+6]):im.paste(card,((j%2)*896,(j//2)*390))
 p=ins/'pages'/f'{first//6+1:03d}.png';p.parent.mkdir(exist_ok=True);im.save(p);pages.append({'path':str(p.relative_to(lib)),'sha256':sha(p),'frames':[n for n,_ in cards[first:first+6]]})
(ins/'manifest.json').write_text(json.dumps({'clip_id':cid,'status':'source_only_candidate_pages_pending_actual_review','raw_tracking_manifest_sha256':sha(raw/'manifest.json'),'exact_seed_manifest_sha256':sha(out/'manifest.json'),'original_source_frames':bindings,'pages':pages},ensure_ascii=False,indent=2)+'\n',encoding='utf8');print(out);print(ins,len(pages),'pages')