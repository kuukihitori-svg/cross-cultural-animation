"""Render source/candidate material comparisons using each clip's fixed transform.

These are source geometry proposals, never evidence that corrected RGB passed.
"""
from pathlib import Path
import argparse,hashlib,json,cv2,numpy as np
from PIL import Image,ImageDraw,ImageFont,ImageOps
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def main():
 ap=argparse.ArgumentParser(description=__doc__);ap.add_argument('--library',type=Path,default=Path('丽兹素材库'));ap.add_argument('--id',required=True);ap.add_argument('--track',type=Path,required=True);a=ap.parse_args();cv2.setNumThreads(2)
 lib=a.library.resolve();track=a.track.resolve();d=json.loads((track/'manifest.json').read_text(encoding='utf8'));assert d['clip_id']==a.id
 meta=json.loads((lib/f'人物透明序列/{a.id}/metadata.json').read_text(encoding='utf8'));s=meta['transform']['scale'];tx,ty=meta['transform']['translation']
 dest=track/'source_material_review_with_inner';dest.mkdir(exist_ok=True)
 font=ImageFont.truetype('C:/Windows/Fonts/arial.ttf',16)
 colours={'jacket':[25,230,110],'hair_mid':[235,60,175],'protected_face':[20,190,245],'protected_white_bow':[190,225,50],'cuffs':[75,80,245],'gloves':[240,130,25],'brown_boot':[240,140,40],'navy_boot':[100,160,245],'skirt_inner':[20,210,95]}
 entries={(r['frame'],r['object_id']):r for r in d['candidates']if r['direction']=='forward'};cards={v:[]for v in ['head','upper','lower']};recs=[];pages=[]
 for n in range(d['original_frame_range'][0],d['original_frame_range'][1]+1):
  source=lib/f'.cache/frames/{a.id}/frame_{n:06}.png';rgb=np.array(Image.open(source).convert('RGB'));rgba=np.array(Image.open(lib/f'人物透明序列/{a.id}/frame_{n:06}.png'));yy,xx=np.indices(rgb.shape[:2],np.float32);alpha=cv2.remap(rgba[:,:,3],xx*s+tx,yy*s+ty,cv2.INTER_LINEAR)>10
  ys,xs=np.where(alpha);x0,x1=int(xs.min()),int(xs.max())+1;y0,y1=int(ys.min()),int(ys.max())+1;span=y1-y0;masks={}
  for o in d['objects']:
   k=int(o['object_id']);e=entries[n,k];p=lib/e['path'];assert sha(p)==e['sha256'];masks[k]=(np.array(Image.open(p))>127)&alpha
  ranges={'head':(max(0,y0-8),round(y0+.40*span)),'upper':(round(y0+.17*span),round(y0+.62*span)),'lower':(round(y0+.53*span),min(rgb.shape[0],y1+8))}
  for view,(lo,hi)in ranges.items():
   ov=rgb.copy()
   for o in d['objects']:
    mat=o['material'];allow=mat in {'hair_mid','protected_face','protected_white_bow'}if view=='head'else mat not in {'brown_boot','navy_boot'}if view=='upper'else mat in {'brown_boot','navy_boot','protected_skin','skirt_inner'}
    if allow:
     mask=masks[int(o['object_id'])];ov[mask]=(ov[mask]*.55+np.array(colours.get(mat,[20,190,245]))*.45).astype(np.uint8)
   box=(max(0,x0-12),lo,min(rgb.shape[1],x1+12),hi);orig=Image.fromarray(rgb).crop(box);new=Image.fromarray(ov).crop(box);sz=ImageOps.contain(orig,(430,330),Image.Resampling.NEAREST).size
   card=Image.new('RGB',(872,360),'white');card.paste(orig.resize(sz,Image.Resampling.NEAREST),((430-sz[0])//2,30));card.paste(new.resize(sz,Image.Resampling.NEAREST),(442+(430-sz[0])//2,30));ImageDraw.Draw(card).text((3,5),f'{a.id} SOURCE {n:03} {view}: original | material candidate',font=font,fill='black');cards[view].append((n,card));recs.append(dict(frame=n,view=view,source_sha256=sha(source),crop=box))
 for view,lst in cards.items():
  for i in range(0,len(lst),6):
   im=Image.new('RGB',(1744,1080),'white')
   for j,(_,card)in enumerate(lst[i:i+6]):im.paste(card,((j%2)*872,(j//2)*360))
   p=dest/view/f'page_{i//6+1:03}.png';p.parent.mkdir(exist_ok=True);im.save(p);pages.append(dict(view=view,path=str(p),sha256=sha(p),frames=[n for n,_ in lst[i:i+6]]))
 (dest/'manifest.json').write_text(json.dumps(dict(clip_id=a.id,status='source_geometry_rendered_pending_actual_viewing',tracking_manifest_sha256=sha(track/'manifest.json'),source_metadata_sha256=sha(lib/f'人物透明序列/{a.id}/metadata.json'),palette_applied=False,legend=colours,frames=recs,pages=pages),ensure_ascii=False,indent=2)+'\n',encoding='utf8');print(dest,len(pages),flush=True)
if __name__=='__main__':main()
