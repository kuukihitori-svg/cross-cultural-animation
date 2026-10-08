"""Verify an isolated Liz task package without grading or changing evidence."""
from pathlib import Path
import argparse, hashlib, json

def sha(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--root',type=Path,default=Path(__file__).resolve().parent.parent)
    args=ap.parse_args();root=args.root.resolve()
    manifest=json.loads((root/'任务包清单.json').read_text(encoding='utf-8-sig'))
    for row in manifest['files']:
        rel=Path(row['path']);p=(root/rel).resolve()
        if not p.is_relative_to(root) or not p.is_file():raise ValueError(f'Missing/unsafe package member: {rel}')
        if p.stat().st_size!=row['bytes'] or sha(p)!=row['sha256']:raise ValueError(f'Changed package member: {rel}')
    task=json.loads((root/'任务范围.json').read_text(encoding='utf-8-sig'))
    if task['ids']!=manifest['ids']:raise ValueError('Task ID scope mismatch')
    print('文件完整性通过；这不是校色验收。',len(manifest['files']),manifest['total_bytes'],'bytes',task['ids'],flush=True)

if __name__=='__main__':main()
