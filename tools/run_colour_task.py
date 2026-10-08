"""Run an explicitly requested stage only for this isolated package's five IDs."""
from pathlib import Path
import argparse, json, os, subprocess, sys

def main():
    root=Path(__file__).resolve().parent.parent
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('stage',choices=['restore','draft','images','review','videos','audit'])
    ap.add_argument('--ids',nargs='+',required=True)
    ap.add_argument('--frames',nargs='+',type=int)
    args=ap.parse_args()
    scope=json.loads((root/'任务范围.json').read_text(encoding='utf-8-sig'))
    if len(set(args.ids))!=len(args.ids) or not set(args.ids)<=set(scope['ids']):
        raise ValueError('仅允许任务范围.json内的5个原始全局ID；禁止覆盖已验收样片或其他组。')
    if args.frames and args.stage!='draft':raise ValueError('--frames only for draft')
    if args.stage=='draft' and not args.frames:raise ValueError('Draft requires --frames')
    stages={'restore':['restore_source_frames.py','--out','丽兹素材库'],
            'draft':['build_colour_library.py','--force','--frames',*map(str,args.frames or [])],
            'images':['build_colour_library.py','--force','--images-only'],
            'review':['build_colour_review.py'],
            'videos':['build_colour_library.py','--videos-only'],
            'audit':['audit_colour_library.py']}
    name,*flags=stages[args.stage]
    cmd=[sys.executable,'-X','utf8',str(root/'tools'/name),*flags,'--ids',*args.ids]
    env=dict(os.environ,OMP_NUM_THREADS='2',OPENBLAS_NUM_THREADS='2',MKL_NUM_THREADS='2')
    print('仅运行用户选择的单步，不推送、不定时、不自动判定验收。',flush=True)
    subprocess.run(cmd,cwd=root,env=env,check=True)

if __name__=='__main__':main()
