"""Plan or explicitly apply the five-clip group01 delivery to its existing D: pack.

Default is read-only. Every handoff, strict result, current frame/mask and review
binding must pass before --apply can write anything. Never deletes pack files.
"""
from pathlib import Path
import argparse, datetime, hashlib, html, json, re, shutil, sys

IDS = ['LZ016', 'LZ025', 'LZ026', 'LZ027', 'LZ039']
COUNTS = dict(zip(IDS, [121, 121, 97, 145, 121]))
DEFAULT_DEST = Path('D:/丽兹校色任务/01_回旋与举指')
PART = Path('丽兹素材库/统一校色/v1')
HANDOFF = Path('审阅/交接/第01组_20261008')
FOLDERS = ['人物透明序列', '裙子蒙版', '上衣保护蒙版', '非裙保护蒙版', '原色保护蒙版', '应用蒙版', '预览']
READ = lambda p: json.loads(p.read_text(encoding='utf-8-sig'))

def sha(p):
    with p.open('rb') as f: return hashlib.file_digest(f, 'sha256').hexdigest()

def safe(base, rel):
    p = (base / rel).resolve()
    if not p.is_relative_to(base.resolve()): raise ValueError(f'Unsafe path: {rel}')
    return p

def bound(base, rel, expected):
    p = safe(base, rel)
    if not p.is_file() or sha(p) != expected: raise ValueError(f'Hash mismatch/missing: {p}')
    return p

def write(p, obj):
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(obj, ensure_ascii=False, indent=2)+'\n', encoding='utf8')

def validate(root):
    v = root / PART; results = {}; missing = []
    for cid in IDS:
        p = v / HANDOFF / f'{cid}_完成交接.json'
        if not p.is_file(): missing.append(str(p))
    if missing: raise ValueError('Five strict handoffs are required; missing: '+', '.join(missing))
    for cid in IDS:
        hp = v / HANDOFF / f'{cid}_完成交接.json'; h = READ(hp)
        if h.get('clip_id') != cid or h.get('frame_count') != COUNTS[cid] or h.get('unresolved_issues'):
            raise ValueError(f'Incomplete/wrong handoff: {cid}')
        s = h['strict_result']
        if s['status'] != 'passed' or s['id'] != cid or s['frame_count'] != COUNTS[cid]:
            raise ValueError(f'Strict not passed: {cid}')
        for a in h['artifacts']: bound(v, a['path'], a['sha256'])
        mp = bound(v, s['metadata_path'], s['metadata_sha256']); m = READ(mp)
        bound(v, f'材质标注/{cid}.json', s['config_sha256'])
        if m['config_sha256'] != s['config_sha256'] or m['status'] != 'export_complete_visual_review_pending':
            raise ValueError(f'Stale final metadata: {cid}')
        bound(root/'丽兹素材库', f'人物透明序列/{cid}/metadata.json', m['source_metadata_sha256'])
        if [r['frame'] for r in m['frames']] != list(range(1, COUNTS[cid]+1)):
            raise ValueError(f'Incomplete frame order: {cid}')
        for r in m['frames']:
            name = f'frame_{r["frame"]:06}.png'
            bound(v, f'人物透明序列/{cid}/{name}', r['output_rgba_sha256'])
            for folder, digest in r['masks_sha256'].items(): bound(v, f'{folder}/{cid}/{name}', digest)
        for item in m['engine_snapshot']['files']: bound(v, item['path'], item['sha256'])
        human = READ(bound(v, s['manual_review_path'], s['manual_review_sha256']))
        review = READ(bound(v, s['review_manifest_path'], s['review_manifest_sha256']))
        if human['review_manifest_sha256'] != s['review_manifest_sha256'] or review['sample_metadata_sha256'] != sha(mp):
            raise ValueError(f'Stale review/metadata binding: {cid}')
        if human['status'] != 'passed' or human['metadata_sha256'] != sha(mp) or human['unresolved_issues']:
            raise ValueError(f'Stale manual evidence: {cid}')
        if human['reviewed_frames'] != list(range(1, COUNTS[cid]+1)):
            raise ValueError(f'Missing actual frame review: {cid}')
        expected = {(p['path'],p['sha256']) for p in review['pages']}
        if expected != {(p['path'],p['sha256']) for p in human['viewed_pages']}:
            raise ValueError(f'Missing actual review pages: {cid}')
        for p,digest in expected: bound(v,p,digest)
        for q in s['videos'].values(): bound(v,q['path'],q['sha256'])
        results[cid] = {'handoff': h, 'handoff_sha256': sha(hp), 'metadata': m, 'strict': s}
    return results

def plan_files(root, results):
    v = root / PART; files = set()
    def add(p):
        if p.is_dir():
            for child in p.rglob('*'):
                if child.is_file(): files.add(child)
        elif p.is_file(): files.add(p)
        else: raise ValueError(f'Missing delivery input: {p}')
    for cid in IDS:
        for folder in FOLDERS: add(v/folder/cid)
        add(v/f'材质标注/{cid}.json'); add(v/f'审阅/全帧/{cid}'); add(v/f'审阅/人工复核/{cid}.json')
        if (v/f'审阅/{cid}').is_dir(): add(v/f'审阅/{cid}')
        for item in results[cid]['handoff']['artifacts']: add(safe(v,item['path']))
        for row in results[cid]['strict']['videos'].values(): add(safe(v,row['path']))
    # Include named clip evidence throughout the formal review tree, including
    # native supplements / boundary bundles. Shared/global progress is excluded.
    for p in (v/'审阅').rglob('*'):
        if not p.is_file(): continue
        rel = p.relative_to(v/'审阅').as_posix(); found = set(re.findall(r'LZ\d{3}', rel, re.I))
        found = {x.upper() for x in found}
        if found and found <= set(IDS): files.add(p)
    for cid in IDS:
        for item in results[cid]['metadata']['engine_snapshot']['files']: add(safe(v,item['path']))
    add(root/'tools/verify_colour_task_pack.py'); add(root/'tools/sync_group01_delivery.py')
    for name in ['完成报告.html', '完成状态.json']:
        add(v / HANDOFF / name)
    add(v/'第01组.html')
    # No global index / original media / reference assets are included in writes.
    for p in files:
        if not p.resolve().is_relative_to(root): raise ValueError(f'External input: {p}')
        found = {x.upper() for x in re.findall(r'LZ\d{3}', p.relative_to(root).as_posix(), re.I)}
        if found - set(IDS): raise ValueError(f'Out-of-group file: {p}')
    return sorted(files)

def browser(results, names):
    cards=[]; payload={}
    for cid in IDS:
        m=results[cid]['metadata'];payload[cid]={'count':COUNTS[cid], 'pts':[f['time_sec'] for f in m['frames']]}
        cards.append(f'''<article id="{cid}"><h2>{cid} · {html.escape(names[cid])}</h2><p>{COUNTS[cid]} 帧 · strict 已通过</p>
<video controls preload="metadata" data-id="{cid}" src="{html.escape(m['comparison_video'],quote=True)}"></video>
<p class="time">{cid} · 视频第 1 帧</p><p><a href="{html.escape(m['alpha_video'],quote=True)}">透明 WebM</a> · <a href="审阅/人工复核/{cid}.json">验收记录</a> · <a href="审阅/全帧/{cid}/manifest.json">逐帧审阅</a></p>
<label>PNG 原帧号 <input class="frame" data-id="{cid}" type="number" min="1" max="{COUNTS[cid]}" value="1"></label>
<img class="png" id="png-{cid}" loading="lazy" src="人物透明序列/{cid}/frame_000001.png" alt="{cid} 透明PNG"></article>''')
    return '''<!doctype html><html lang="zh-CN"><meta charset="utf-8"><title>第01组 · 已验收605帧</title><style>
body{font:16px system-ui;margin:24px;background:#f4f1fa;color:#292333}main{display:grid;grid-template-columns:repeat(auto-fit,minmax(440px,1fr));gap:24px}article{padding:20px;background:white;border-radius:14px}video{width:100%;background:#ddd}.png{display:block;max-width:100%;max-height:560px;background:repeating-conic-gradient(#ddd 0 25%,#fff 0 50%) 0/24px 24px}input{width:80px}a{color:#624292}</style>
<h1>第01组：5段 / 605帧</h1><p>透明 PNG 保留原 alpha、尺寸与动作。WebM/MP4 用于预览。仅展示本组五段，无自动上传或定时任务。</p><p><a href="../../校色样片/v4/index.html">已确认 v4 方法样片</a></p><main>'''+''.join(cards)+'''</main><script>
const clips='''+json.dumps(payload,ensure_ascii=False)+''';
document.querySelectorAll('video').forEach(v=>v.addEventListener('timeupdate',()=>{const p=clips[v.dataset.id].pts;let i=0;while(i+1<p.length&&p[i+1]<=v.currentTime+.001)i++;v.parentNode.querySelector('.time').textContent=v.dataset.id+' · 视频第 '+(i+1)+' 帧 · '+v.currentTime.toFixed(3)+' 秒'}));
document.querySelectorAll('.frame').forEach(n=>n.addEventListener('change',()=>{let f=Math.max(1,Math.min(clips[n.dataset.id].count,Math.round(Number(n.value)||1)));n.value=f;document.getElementById('png-'+n.dataset.id).src='人物透明序列/'+n.dataset.id+'/frame_'+String(f).padStart(6,'0')+'.png'}));
</script></html>'''

def apply(root, dest, results, files):
    # Exact expected existing pack only. Never remove/move directories.
    if dest.resolve() != DEFAULT_DEST.resolve(): raise ValueError('Apply destination must be the exact group01 pack')
    if READ(dest/'任务范围.json')['ids'] != IDS: raise ValueError('Existing destination has wrong IDs')
    stamp=datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    archive=safe(dest,Path('历史状态归档')/stamp);archive.mkdir(parents=True,exist_ok=False)
    docs=['任务说明.md','任务范围.json','当前状态.json','任务包清单.json','AGENTS.md','index.html',str(PART/'index.html')]
    for rel in docs:
        src=safe(dest,rel)
        if src.is_file():
            q=safe(archive,rel);q.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(src,q)
    copied=[]
    for src in files:
        rel=src.relative_to(root);q=safe(dest,rel);digest=sha(src)
        if not q.is_file() or sha(q)!=digest:
            q.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(src,q)
        if sha(q)!=digest:raise ValueError(f'Copy verification failed: {rel}')
        copied.append({'path':rel.as_posix(),'sha256':digest,'bytes':q.stat().st_size})
    assets=READ(root/'丽兹素材库/索引/assets.json')['assets'];byid={a['id']:a for a in assets};names={cid:byid[cid]['short_name'] for cid in IDS}
    scope=READ(archive/'任务范围.json')
    if 'source_root_progress_binding' in scope:
        scope['historical_source_root_progress_binding']=scope.pop('source_root_progress_binding')
    scope['progress_binding_note']='Historical global-stop binding is retained only for provenance; this delivery claims acceptance of these five clips only.'
    scope.update(all_pending=False,all_accepted=True,status='five_clips_strict_passed',frame_count=605,accepted_ids=IDS,automatic_upload=False,scheduled_jobs=False,updated_at=stamp)
    scope['previous_scope_archive']=(archive/'任务范围.json').relative_to(dest).as_posix();write(dest/'任务范围.json',scope)
    clips=[]
    for cid in IDS:
        r=results[cid];s=r['strict'];clips.append({'id':cid,'short_name':names[cid],'frame_count':COUNTS[cid],'status':'accepted_strict_passed','formal_png_count':COUNTS[cid],'canonical_recipe_sha256':s['config_sha256'],'formal_metadata_sha256':s['metadata_sha256'],'formal_review_manifest_sha256':s['review_manifest_sha256'],'handoff_sha256':r['handoff_sha256'],'original_quality_limits':byid[cid].get('quality_notes',[]),'source_quality_notes':byid[cid].get('source_quality_notes',[]),'transparent_quality_notes':byid[cid].get('transparent_quality_notes',[]),'unresolved_issues':[]})
    write(dest/'当前状态.json',{'status':'group01_completed_strict_verified','ids':IDS,'frame_count':605,'clips':clips,'updated_at':stamp,'history_archive':archive.relative_to(dest).as_posix(),'scope_note':'Only group01 acceptance. Existing global-stop snapshot is historical, not a new global progress claim.'})
    oldtext=(archive/'任务说明.md').read_text(encoding='utf-8-sig');method=''
    if '## v4方法与已知陷阱' in oldtext:method=oldtext.split('## v4方法与已知陷阱',1)[1].split('## 依赖与单步命令',1)[0]
    lines=['# 第01组完成交接：5段 / 605帧','', '本包五段已经实际全帧审阅并通过独立 strict 校验。仅更新本组，原片、原 RGBA、v4 参考保持不变。旧状态、旧说明和旧清单已归档到 '+archive.relative_to(dest).as_posix()+'。','', '打开 `index.html` 查看本组动画；每段都有视频帧号及独立 PNG 选帧。验收记录在 `丽兹素材库/统一校色/v1/审阅/交接/第01组_20261008`。','', '|编号|名称|帧数|状态|','|---|---|---:|---|']
    lines += [f'|{cid}|{names[cid]}|{COUNTS[cid]}|strict 已通过|' for cid in IDS]
    lines += ['', '运行 `python tools/verify_colour_task_pack.py` 校验交付文件完整性。PNG 是精确 alpha 交付，预览视频采用有损编码。原片已有的线稿、光照或透明边缘限制保留在各片验收记录。','', '不自动上传 GitHub，不设置计划任务，不启动其他组。`全库停工状态.json` 和历史交接仅是旧快照，当前本组状态以 `当前状态.json` 和五份完成交接为准。','', '## v4方法与已知陷阱',method]
    (dest/'任务说明.md').write_text('\n'.join(lines),encoding='utf8')
    (dest/'AGENTS.md').write_text('# 第01组交付约定\n\n只包含 LZ016、LZ025、LZ026、LZ027、LZ039，共605帧，现已验收。先读任务说明.md与当前状态.json。已验收产物保持不变；需要修订时新建版本并取得新审阅证据。保留原片、原RGBA、alpha、固定变换与v4参考。不自动上传、不创建定时任务、不启动其他组。\n',encoding='utf8')
    (dest/PART/'index.html').write_text(browser(results,names),encoding='utf8')
    (dest/'index.html').write_text('<!doctype html><meta charset="utf-8"><title>第01组完成交接</title><h1>第01组：5段 / 605帧已验收</h1><p><a href="丽兹素材库/统一校色/v1/index.html">打开动画与逐帧查看器</a></p><p><a href="任务说明.md">任务说明</a> · <a href="当前状态.json">当前状态</a></p>',encoding='utf8')
    write(dest/'本轮回交记录.json',{'ids':IDS,'frame_count':605,'updated_at':stamp,'source_root':str(root),'archive':archive.relative_to(dest).as_posix(),'copied':copied,'handoffs':{cid:results[cid]['handoff_sha256'] for cid in IDS}})
    entries=[]
    for p in sorted(dest.rglob('*')):
        if p.is_file() and p!=dest/'任务包清单.json': entries.append({'path':p.relative_to(dest).as_posix(),'bytes':p.stat().st_size,'sha256':sha(p)})
    write(dest/'任务包清单.json',{'version':2,'status':'copied_hash_verified_group01_strict_accepted','ids':IDS,'frame_count':605,'created_at':stamp,'file_count':len(entries),'total_bytes':sum(p['bytes'] for p in entries),'files':entries})
    print('Applied group01; copies verified, old docs archived, package manifest rebuilt.',flush=True)

def main():
    ap=argparse.ArgumentParser(description=__doc__);ap.add_argument('--root',type=Path,default=Path(__file__).resolve().parent.parent);ap.add_argument('--destination',type=Path,default=DEFAULT_DEST);ap.add_argument('--apply',action='store_true');a=ap.parse_args();root=a.root.resolve();dest=a.destination.resolve()
    try:
        results=validate(root);files=plan_files(root,results)
        print(json.dumps({'mode':'apply' if a.apply else 'dry-run','ids':IDS,'frames':605,'destination':str(dest),'file_count':len(files),'source_bytes':sum(p.stat().st_size for p in files),'scope':'five strict-passed clips only; originals/reference are not written'},ensure_ascii=False,indent=2))
        if a.apply: apply(root,dest,results,files)
        else: print('Dry-run only: no destination changes. Use --apply after root review and filesystem approval.')
    except (ValueError,KeyError,FileNotFoundError) as e:
        print('Preflight blocked before copying: '+str(e),file=sys.stderr);return 2
    return 0

if __name__=='__main__':raise SystemExit(main())
