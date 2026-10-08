"""Copy an ignored proposal track and restore exact native source seed bytes."""
from pathlib import Path
import argparse,hashlib,json,shutil

def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def main():
 ap=argparse.ArgumentParser(description=__doc__);ap.add_argument('--library',type=Path,default=Path('丽兹素材库'));ap.add_argument('--track',type=Path,required=True);a=ap.parse_args()
 lib=a.library.resolve();src=a.track.resolve();dst=src.with_name(src.name+'_source_seed_exact')
 assert src.is_relative_to(lib/'.cache/sam2-local/tracks')
 d=json.loads((src/'manifest.json').read_text(encoding='utf8'));assert d['status']=='candidate_masks_only_pending_actual_inspection'
 overrides={(int(o['object_id']),int(p['frame'])):p for o in d['objects']for p in o['prompts']}
 restored=[]
 for c in d['candidates']:
  original=lib/c['path'];assert sha(original)==c['sha256'];target=dst/original.relative_to(src);target.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(original,target)
  key=(c['object_id'],c['frame'])
  if key in overrides:
   p=overrides[key];seed=Path(p['mask_path']);assert sha(seed)==p['sha256'];shutil.copyfile(seed,target);restored.append({'object_id':key[0],'frame':key[1],'direction':c['direction'],'sam_resized_sha256':c['sha256'],'exact_source_mask_sha256':p['sha256']})
  c.update(path=target.relative_to(lib).as_posix(),sha256=sha(target))
 d.update(original_tracking_manifest_sha256=sha(src/'manifest.json'),exact_source_seed_restorations=restored,status='candidate_native_anchors_restored_pending_actual_inspection')
 (dst/'manifest.json').write_text(json.dumps(d,ensure_ascii=False,indent=2)+'\n',encoding='utf8');print(dst,sha(dst/'manifest.json'),len(restored),flush=True)
if __name__=='__main__':main()
