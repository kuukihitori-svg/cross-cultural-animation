"""Create ignored local SAM 2 video mask proposals from explicit source prompts.

No grading file, original image, delivery PNG or alpha is changed. Inputs and
every seed/candidate are bound by hashes. Candidates need actual inspection.
Run this in the isolated cached GPU environment, not the grading environment.
"""
from pathlib import Path
import argparse
import hashlib
import json
import time
import numpy as np
from PIL import Image
import torch
from sam2.build_sam import build_sam2_video_predictor


def sha(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()
def save(path,value):
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps(value,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--library',type=Path,default=Path('丽兹素材库'))
    ap.add_argument('--id',required=True);ap.add_argument('--prompts',type=Path,required=True)
    ap.add_argument('--start',type=int,default=1);ap.add_argument('--end',type=int,required=True)
    args=ap.parse_args();library=args.library.resolve();prompts=json.loads(args.prompts.read_text(encoding='utf-8'))
    root=library/'.cache/sam2-local';provenance=json.loads((root/'provenance.json').read_text())
    dest=root/'tracks'/args.id/f'{args.start:06d}_{args.end:06d}_{sha(args.prompts)[:12]}'
    frames=dest/'jpeg_inputs';frames.mkdir(parents=True,exist_ok=True)
    bindings=[]
    for n in range(args.start,args.end+1):
        source=library/'.cache/frames'/args.id/f'frame_{n:06d}.png'
        output=frames/f'{n-args.start:05d}.jpg'
        Image.open(source).convert('RGB').save(output,quality=97,subsampling=0)
        bindings.append({'frame':n,'original_source_sha256':sha(source),'candidate_jpeg_sha256':sha(output)})
    started=time.monotonic(); torch.set_num_threads(2)
    if not torch.cuda.is_available():raise RuntimeError('Local CUDA unavailable; proposals not run')
    record={'status':'tracking_in_progress','clip_id':args.id,'original_frame_range':[args.start,args.end],
        'tool_sha256':sha(__file__),'prompt_manifest_sha256':sha(args.prompts),
        'model':provenance,'device':torch.cuda.get_device_name(),'torch_version':torch.__version__,
        'zero_based_index_offset':args.start,'inputs':bindings,'objects':prompts['objects'],'candidates':[]}
    save(dest/'manifest.json',record)
    with torch.inference_mode(),torch.autocast('cuda',dtype=torch.bfloat16):
        predictor=build_sam2_video_predictor('configs/sam2.1/sam2.1_hiera_t.yaml',
            str(root/'sam2.1_hiera_tiny.pt'),device='cuda',apply_postprocessing=False,vos_optimized=False)
        state=predictor.init_state(str(frames),offload_video_to_cpu=True,offload_state_to_cpu=True,
                                   async_loading_frames=False)
        seed_records=[]
        for obj in prompts['objects']:
            for prompt in obj['prompts']:
                n=int(prompt['frame']);path=Path(prompt['mask_path']).resolve()
                if not args.start<=n<=args.end:raise ValueError('Seed outside selected original range')
                mask=np.asarray(Image.open(path).convert('L'))>127
                if sha(path)!=prompt['sha256']:raise ValueError('Seed SHA changed')
                predictor.add_new_mask(state,frame_idx=n-args.start,obj_id=int(obj['object_id']),mask=mask)
                seed_records.append({'object_id':obj['object_id'],'frame':n,'source_mask_sha256':sha(path)})
        first=min(x['frame'] for x in seed_records)-args.start
        result={}
        # Each direction remains an explicit candidate; the source seed is kept.
        for direction,reverse in [('forward',False),('backward',True)]:
            for idx,obj_ids,logits in predictor.propagate_in_video(state,start_frame_idx=first,reverse=reverse):
                n=idx+args.start;mask=(logits[:,0]>0).cpu().numpy().astype(np.uint8)*255
                for obj_id,plane in zip(obj_ids,mask):
                    path=dest/direction/f'object_{obj_id}'/f'frame_{n:06d}.png';path.parent.mkdir(parents=True,exist_ok=True)
                    Image.fromarray(plane).save(path)
                    result[(direction,n,int(obj_id))]={'direction':direction,'frame':n,'object_id':int(obj_id),
                        'path':path.relative_to(library).as_posix(),'sha256':sha(path),'source_pixels':int(np.count_nonzero(plane))}
                if idx%10==0:print(args.id,direction,'source frame',n,flush=True)
        record['seed_bindings']=seed_records;record['candidates']=list(result.values())
        record['elapsed_seconds']=round(time.monotonic()-started,3)
        record['peak_gpu_allocated_bytes']=torch.cuda.max_memory_allocated()
        record['status']='candidate_masks_only_pending_actual_inspection';save(dest/'manifest.json',record)
        print(args.id,record['status'],record['elapsed_seconds'],'seconds',flush=True)


if __name__=='__main__':main()
