from pathlib import Path
import sys,json,hashlib,cv2,numpy as np
from PIL import Image
sys.path.insert(0,str(Path('tools').resolve()))
from build_colour_library import read,write,sha,fixed_tone,view_pair
from colour_full_masks import iter_full_masks
from colour_full_palette import grade_frame_palette
from grade_colour_samples import union_crop
lib=Path('丽兹素材库').resolve();target=lib/'统一校色/v1';cid=sys.argv[1];cfg=Path(sys.argv[2]).resolve();numbers=list(map(int,sys.argv[3:]));out=target/'.cache/candidate_rgb'/cid/sha(cfg)[:12];out.mkdir(parents=True,exist_ok=True);(out/'recipe.json').write_bytes(cfg.read_bytes());cv2.setNumThreads(2);meta=read(lib/'人物透明序列'/cid/'metadata.json');tone,tonens=fixed_tone(lib,target,cid,cfg,out/'tone');rec=[]
for row in iter_full_masks(lib,cid,out/'masks',config_path=cfg,frame_numbers=numbers):
 n=row['frame'];name=f'frame_{n:06d}.png';p=lib/'人物透明序列'/cid/name;rgba=np.array(Image.open(p).convert('RGBA'));new=rgba.copy();x0,y0,x1,y1=row['roi_xyxy'];sl=np.s_[y0:y1,x0:x1];eligible=np.rint(row['skirt']*255).astype(np.uint8);materials=row['material_masks'];materials['skirt']=eligible.astype(np.float32)/255;inner=np.minimum(row['inner'],eligible.astype(np.float32)/255);rgb,labels,stats=grade_frame_palette(rgba[sl][...,:3],rgba[sl][...,3],materials,skirt_eligible=eligible,skirt_inner=inner,skirt_tone_range=tone,skirt_protection=row['protected_nonskirt']);new[sl][...,:3]=rgb;assert np.array_equal(rgba[...,3],new[...,3]);dest=out/name;Image.fromarray(new).save(dest);pair=view_pair(Image.fromarray(rgba),Image.fromarray(new),union_crop(meta),cid,n,0);pair.save(out/f'whole_{n:03d}.png');rec.append({'frame':n,'source_rgba_sha256':sha(p),'draft_rgba_sha256':sha(dest),'stats':stats});print(cid,n,'candidate RGB',flush=True)
write(out/'manifest.json',{'status':'candidate_RGB_only_pending_actual_review','id':cid,'config_path':str(cfg),'config_sha256':sha(cfg),'tone':tone,'tone_anchor_frames':tonens,'frames':rec});print(out,flush=True)
