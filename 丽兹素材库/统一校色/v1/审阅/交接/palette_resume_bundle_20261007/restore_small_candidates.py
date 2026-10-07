"""Restore only saved annotation files, never deliveries or source/alpha caches.

Run from the project root after reading the handoff. It does not launch SAM,
render, grade, publish, change alpha or mark any proposal accepted.
"""
from pathlib import Path
import argparse,json,hashlib,shutil,ntpath
H=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
def main():
 ap=argparse.ArgumentParser(description=__doc__);ap.add_argument('--project',type=Path,default=Path.cwd());a=ap.parse_args();root=a.project.resolve();lib=root/'丽兹素材库';bundle=Path(__file__).resolve().parent;manifest=json.loads((bundle/'payload_manifest.json').read_text(encoding='utf8'))
 for item in manifest['files']:
  source=(bundle/item['bundle_relative_path']).resolve();dest=(lib/item['library_relative_restore_path']).resolve()
  if not source.is_relative_to(bundle) or not dest.is_relative_to(lib):raise ValueError('Path outside approved handoff/library')
  if H(source)!=item['sha256']:raise ValueError('Saved handoff SHA mismatch: '+str(source))
  if dest.exists() and H(dest)!=item['sha256']:raise ValueError('Existing file differs; preserve it and inspect manually: '+str(dest))
  if not dest.exists():dest.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(source,dest)
 for label in ['image_10df3613e1cd','polished']:
  folder=lib/'.cache/sam2-local/prompts/LZ020'/label;original=folder/'prompts.json';j=json.loads(original.read_text(encoding='utf8'))
  for obj in j['objects']:
   for p in obj['prompts']:
    q=folder/ntpath.basename(p['mask_path'])
    if H(q)!=p['sha256']:raise ValueError('Seed binary differs')
    p['mask_path']=str(q.resolve())
  j['status']='restored_candidate_only_not_accepted';j['original_handoff_manifest_sha256']=H(original)
  (folder/'prompts_portable.json').write_text(json.dumps(j,ensure_ascii=False,indent=2)+'\n',encoding='utf8')
 print('Small source annotation candidates restored; no inference/export was run.')
if __name__=='__main__':main()
