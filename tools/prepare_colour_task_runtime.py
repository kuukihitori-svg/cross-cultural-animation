"""Create new runtime copies of historic prompt JSONs after a package moves.

Original manifests and review evidence keep their bytes and hashes. This tool
does not install dependencies, infer masks, edit recipes, or mark a clip passed.
"""
from pathlib import Path
import argparse, hashlib, json, zipfile

def sha(path):
    with path.open('rb') as stream:return hashlib.file_digest(stream,'sha256').hexdigest()

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--root',type=Path,default=Path(__file__).resolve().parent.parent)
    ap.add_argument('--prompt',type=Path)
    ap.add_argument('--extract-sam-source',action='store_true')
    args=ap.parse_args();root=args.root.resolve();library=root/'丽兹素材库'
    if args.extract_sam_source:
        base=library/'.cache/sam2-local';provenance=json.loads((base/'provenance.json').read_text(encoding='utf8'))
        archive=base/'official-source.zip'
        if sha(archive)!=provenance['zip_sha256']:raise ValueError('SAM source archive SHA mismatch')
        if sha(base/'sam2.1_hiera_tiny.pt')!=provenance['checkpoint_sha256']:raise ValueError('SAM checkpoint SHA mismatch')
        with zipfile.ZipFile(archive) as z:
            for name in z.namelist():
                if not (base/name).resolve().is_relative_to(base.resolve()):raise ValueError('Unsafe source archive member')
            z.extractall(base)
        print('官方SAM源代码已展开；尚未安装依赖或启动推理。',flush=True)
    if args.prompt:
        p=args.prompt.resolve()
        if not p.is_relative_to(root):raise ValueError('Prompt must be in this task package')
        original=json.loads(p.read_text(encoding='utf-8-sig'));bindings=[]
        def visit(value):
            if isinstance(value,list):return [visit(v) for v in value]
            if not isinstance(value,dict):return value
            out={k:visit(v) for k,v in value.items()}
            if 'mask_path' in value:
                old=str(value['mask_path']).replace('\\','/')
                marker='/丽兹素材库/'
                if marker in old:rel=old.split(marker,1)[1]
                elif old.startswith('丽兹素材库/'):rel=old[len('丽兹素材库/'):]
                elif old.startswith('.cache/') or old.startswith('统一校色/'):rel=old
                else:raise ValueError(f'Cannot map historic mask path: {old}')
                q=(library/rel).resolve()
                if not q.is_relative_to(library) or not q.is_file():raise ValueError(f'Missing runtime mask: {rel}')
                actual=sha(q)
                if value.get('sha256') and actual!=value['sha256']:raise ValueError(f'Seed SHA mismatch: {rel}')
                out['mask_path']=str(q);bindings.append({'original_path':value['mask_path'],'runtime_path':str(q),'sha256':actual})
            return out
        revised=visit(original);dest=root/'运行时提示'/f'{p.stem}_{sha(p)[:12]}.json'
        dest.parent.mkdir(parents=True,exist_ok=True)
        if dest.exists():raise FileExistsError(f'Runtime prompt already exists: {dest}')
        dest.write_text(json.dumps(revised,ensure_ascii=False,indent=2)+'\n',encoding='utf8')
        report={'historical_prompt':p.relative_to(root).as_posix(),'historical_prompt_sha256':sha(p),
                'runtime_prompt':dest.relative_to(root).as_posix(),'runtime_prompt_sha256':sha(dest),
                'seed_bindings':bindings,'status':'paths_rebound_only_no_inference_no_approval'}
        dest.with_suffix('.binding.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf8')
        print(dest,flush=True)

if __name__=='__main__':main()
