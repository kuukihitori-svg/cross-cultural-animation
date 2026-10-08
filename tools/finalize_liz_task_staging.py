"""Rebind four already copied task packages to the root's final LZ040 freeze.

Only refreshes packaging documents and their manifest records. It never edits
clip evidence, grades pixels, changes root progress, or copies to the D: root.
"""
from pathlib import Path
from datetime import datetime, timezone
import argparse, hashlib, json, shutil
from stage_liz_colour_tasks import CURRENT_NOTES, instructions

def read(p):return json.loads(p.read_text(encoding='utf-8-sig'))
def write(p,v):p.write_text(json.dumps(v,ensure_ascii=False,indent=2)+'\n',encoding='utf8')
def sha(p):
    with p.open('rb') as s:return hashlib.file_digest(s,'sha256').hexdigest()

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--root',type=Path,default=Path(__file__).resolve().parent.parent)
    ap.add_argument('--notes-only',action='store_true',help='Refresh corrected task notes without claiming LZ040 passed')
    args=ap.parse_args();root=args.root.resolve()
    base=root/'丽兹素材库/统一校色/v1/审阅'
    progress=base/'处理进度.json';state=read(progress)
    if not args.notes_only and 'LZ040' not in {c['id'] for c in state['passed_clips']}:
        raise ValueError('Root has not actually accepted LZ040')
    if not args.notes_only and (state['passed_clip_count']!=24 or state['passed_frame_count']!=2808 or len(state['pending_clips'])!=20):
        raise ValueError('Expected final scope is 24 accepted/2808 frames,20 pending/2396 frames')
    pp=base/'交接/四组任务打包计划.json';plan=read(pp)
    if {c for g in plan['groups'] for c in g['ids']}!=set(state['pending_clips'])-({'LZ040'} if args.notes_only else set()):
        raise ValueError('Final pending IDs differ from staged task groups')
    for group in plan['groups']:
        dest=Path(group['staging_path']).resolve()
        if not dest.is_relative_to(root):raise ValueError('Only workspace staging can be refreshed')
        mp=dest/'任务包清单.json';manifest=read(mp)
        if manifest['ids']!=group['ids']:raise ValueError('Task scope mismatch')
        scope=read(dest/'任务范围.json');scope['source_root_progress_binding']=sha(progress)
        scope['final_stop_snapshot_at']=datetime.now(timezone.utc).isoformat()
        write(dest/'任务范围.json',scope)
        current=read(dest/'当前状态.json');current['source_progress_snapshot']=state
        for clip in current['clips']:
            if clip['id'] in CURRENT_NOTES:clip['handoff_note']=CURRENT_NOTES[clip['id']]
        current['source_progress_sha256']=sha(progress);write(dest/'当前状态.json',current)
        group['states']=current['clips']
        write(dest/'全库停工状态.json',{'status':'notes_only_LZ040_not_claimed_passed' if args.notes_only else 'stopped_after_root_LZ040_acceptance','accepted_clip_count':state['passed_clip_count'],
             'accepted_frame_count':state['passed_frame_count'],'task_pack_pending_clip_count':20,'task_pack_pending_frame_count':2396,
             'source_progress_sha256':sha(progress),'task_ids':group['ids'],'automatic_upload':False,
             'note':'This folder contains five unfinished clips and only three accepted v4 reference clips. The other accepted outputs remain in the main project.'})
        note=dest/'任务说明.md';text=instructions(group['name'],current['clips'],state)
        if not args.notes_only:
            text+='\n\n<!-- final-stop-binding -->\n\n主项目040已实际验收并冻结。最终主项目共24段2808帧验收，剩20段2396帧分在四包；本包5段全部仍未验收。当前全库数量以全库停工状态.json与绑定的进度快照为准，包内历史交接数量仅供追溯。\n'
        note.write_text(text,encoding='utf8')
        updated=['任务范围.json','当前状态.json','全库停工状态.json','任务说明.md']
        for name in ['stage_liz_colour_tasks.py','finalize_liz_task_staging.py']:
            q=dest/'tools'/name;shutil.copy2(root/'tools'/name,q);updated.append(f'tools/{name}')
        files={f['path']:f for f in manifest['files']}
        # The initial running snapshot preceded the explicit Source-alpha and
        # native-source grid supplement. Preserve those original bytes too.
        library=root/'丽兹素材库'
        supplement=[]
        for cid in group['ids']:
            folders=[library/'.cache/alpha'/cid]
            folders += [p for p in (library/'.cache').glob(cid[2:]+'_*') if p.is_dir()]
            for folder in folders:
                if folder.exists():supplement += [p for p in folder.rglob('*') if p.is_file()]
        for source in sorted(set(supplement)):
            rel=source.relative_to(root);q=dest/rel
            expected=sha(source)
            if q.exists():
                if sha(q)!=expected:raise ValueError(f'Existing supplement differs: {rel}')
            else:
                q.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(source,q)
                if sha(q)!=expected:raise ValueError(f'Supplement SHA mismatch: {rel}')
            files[rel.as_posix()]={'path':rel.as_posix(),'sha256':expected,'bytes':q.stat().st_size,'source_relative_path':rel.as_posix()}
        for name in updated:
            p=dest/name;files[name]={'path':name,'sha256':sha(p),'bytes':p.stat().st_size,'generated_pack_document':True}
        manifest['files']=list(files.values());manifest['file_count']=len(files)
        manifest['total_bytes']=sum(f['bytes'] for f in files.values())
        manifest['final_root_progress_sha256']=sha(progress)
        manifest['final_stop_snapshot_at']=datetime.now(timezone.utc).isoformat();write(mp,manifest)
        group.update(package_manifest_sha256=sha(mp),package_file_count=len(files),package_bytes=manifest['total_bytes'])
        print(group['name'],'packaging documents refreshed' if args.notes_only else 'packaging documents rebound to final root freeze',sha(mp),flush=True)
    plan.update(source_progress_sha256=sha(progress),source_passed_clip_count=state['passed_clip_count'],source_passed_frame_count=state['passed_frame_count'],
                LZ040_frozen_in_source='LZ040' in {c['id'] for c in state['passed_clips']},status='four_local_task_snapshots_notes_refreshed' if args.notes_only else 'four_local_task_snapshots_complete_root040_frozen',
                final_stop_snapshot_at=datetime.now(timezone.utc).isoformat())
    write(pp,plan)

if __name__=='__main__':main()
