"""Build labeled, structurally checked native Jianying draft candidates from v5.

No client-import or pixel-equivalence claim is made by this exporter.
"""
from __future__ import annotations
import argparse,copy,datetime as dt,hashlib,json,sys,uuid
from pathlib import Path
from jypack_io import Archive,repack
from patch_v5_layout import patch_v5_layout

ROOT=Path(__file__).resolve().parents[1]
SOURCE=Path('/workspace/reference-materials/cross-cultural-animation/main-cf07899b/files/视频成片/1012/10月8日 (1).jypack')
NAME='1008_双语字幕_v5_剪映转换'
DURATION=423433333

def encode(value):return (json.dumps(value,ensure_ascii=False,separators=(',',':'))+'\n').encode('utf-8')
def sha(path):
 h=hashlib.sha256()
 with Path(path).open('rb') as f:
  for b in iter(lambda:f.read(4*1024**2),b''):h.update(b)
 return h.hexdigest()
def uid(name):return str(uuid.uuid5(uuid.NAMESPACE_URL,'codex-jianying-v5-20261018:'+name)).upper()
def drafts(node):
 yield node
 for mat in node.get('materials',{}).get('drafts',[]):
  if isinstance(mat.get('draft'),dict):yield from drafts(mat['draft'])

def main():
 ap=argparse.ArgumentParser();ap.add_argument('--skip-archives',action='store_true');ap.add_argument('--overwrite',action='store_true');args=ap.parse_args()
 original=Archive(SOURCE); source=json.loads(next((ROOT/'source-original').glob('Timelines/*/template.json')).read_text())
 draft=copy.deepcopy(source); text=json.loads((ROOT/'converted-text.json').read_text())
 stats={'old_text_segments_removed':0,'muted_original_segments':0,'removed_volume_keyframes':0,'nested_drafts':0}
 for node in drafts(draft):
  textids={m['id'] for m in node['materials'].get('texts',[])}
  tracks=[]
  for track in node['tracks']:
   if track['type']=='text':
    stats['old_text_segments_removed']+=len(track.get('segments',[]));continue
   segments=[]
   for seg in track.get('segments',[]):
    if seg.get('material_id') in textids:
     stats['old_text_segments_removed']+=1;continue
    if track['type'] in ['audio','video']:
     seg['last_nonzero_volume']=seg.get('last_nonzero_volume',seg.get('volume',1))
     seg['volume']=0
     retained=[]
     for kf in seg.get('common_keyframes',[]):
      if 'volume' in str(kf.get('property_type','')).lower():stats['removed_volume_keyframes']+=1
      else:retained.append(kf)
     seg['common_keyframes']=retained
     stats['muted_original_segments']+=1
    segments.append(seg)
   track['segments']=segments;tracks.append(track)
  node['tracks']=tracks;node['materials']['texts']=[]
  # Old subtitle recognition caches are UI metadata, not the current v5 subtitles.
  node.setdefault('config',{})['subtitle_taskinfo']=[]
  node['config']['subtitle_sync']=False
  node['config']['lyrics_sync']=False
  if isinstance(node.get('extra_info'),dict):node['extra_info']['subtitle_fragment_info_list']=[]
  for mat in node['materials'].get('drafts',[]):mat['precompile_combination']=False
 stats['layout_patch']=patch_v5_layout(draft)
 # The old compound renders must not conceal the removed original subtitles.
 try:
  from invalidate_compound_caches import invalidate_compound_caches
 except ImportError:
  raise RuntimeError('Compound cache invalidation helper is required before export')
 stats['compound_cache_invalidation']=invalidate_compound_caches(draft)
 media_audit=json.loads((ROOT/'research/media-and-timeline-audit.json').read_text())
 media_mapping={v['material_id']:v for v in media_audit['native_material_path_closure']['media_records']}
 stats['media_path_relocations']=[];stats['inactive_matting_paths_cleared']=[]
 for node in drafts(draft):
  for category in ['videos','audios']:
   for mat in node['materials'].get(category,[]):
    record=media_mapping.get(mat['id'])
    if record and mat.get('path') and record.get('original_archive_entry'):
     before=mat['path'];after=record['original_archive_entry']
     assert after in original.by_name,(mat['id'],after)
     mat['path']=after
     if before!=after:stats['media_path_relocations'].append({'id':mat['id'],'before':before,'after':after})
    matte=mat.get('matting',{})
    if matte.get('path') and matte.get('flag')==0:
     stats['inactive_matting_paths_cleared'].append({'id':mat['id'],'before':matte['path'],'flag':0})
     matte['path']=''

 # Relocate secondary media links such as freeze.source_material_path too.
 path_map={v['native_path']:v['original_archive_entry'] for v in media_mapping.values() if v.get('native_path') and v.get('original_archive_entry')}
 stats['secondary_media_path_relocations']=[]
 def relocate_secondary(value,address='root'):
  if isinstance(value,dict):
   for key,child in value.items():
    location=address+'/'+key
    if isinstance(child,str) and (key=='path' or key.endswith('_path')) and child in path_map:
     target=path_map[child];assert target in original.by_name
     if child!=target:stats['secondary_media_path_relocations'].append({'location':location,'before':child,'after':target})
     value[key]=target
    elif isinstance(child,(dict,list)):relocate_secondary(child,location)
  elif isinstance(value,list):
   for index,child in enumerate(value):relocate_secondary(child,address+'/'+str(index))
 relocate_secondary(draft)
 draft['materials']['texts']=text['materials_texts'];draft['tracks'].extend(text['tracks'])
 audio=copy.deepcopy(source['materials']['audios'][0]);audio.update(id=uid('full-mix-audio'),name='v5完整原声（当前启用）',path='materials/audio/1008-original-mix.wav',type='extract_music',duration=DURATION)
 for k in ['text_id','resource_id','effect_id','music_id','video_id','local_material_id','tts_task_id','request_id','wave_points']:
  if k in audio:audio[k]=[] if k=='wave_points' else ''
 draft['materials']['audios'].append(audio)
 seg=copy.deepcopy(next(t['segments'][0] for t in source['tracks'] if t['type']=='audio' and t.get('segments')))
 seg.update(id=uid('full-mix-segment'),material_id=audio['id'],source_timerange={'start':0,'duration':DURATION},target_timerange={'start':0,'duration':DURATION},speed=1,volume=1,last_nonzero_volume=1,extra_material_refs=[],common_keyframes=[],keyframe_refs=[],render_index=0,track_render_index=len(draft['tracks']),visible=True)
 draft['tracks'].append({'type':'audio','id':uid('full-mix-track'),'flag':0,'attribute':0,'name':'v5完整原声（已启用；原分轨静音保留）','is_default_name':False,'segments':[seg]})
 # Keep original track ordering. All new text render indices are above old visuals.
 for i,t in enumerate(draft['tracks']):
  for s in t.get('segments',[]):s['track_render_index']=i
 now=int(dt.datetime.now(dt.timezone.utc).timestamp()*1e6)
 timeline_id=draft['id'];project_id=uid('project')
 draft.update(name=NAME,duration=DURATION,path='',update_time=now)
 project=json.loads((ROOT/'source-original/Timelines/project.json').read_text());project['id']=project_id;project['update_time']=now
 for t in project['timelines']:
  if t['id']==timeline_id:t['name']='v5双语字幕';t['update_time']=now
 meta=json.loads((ROOT/'research/draft_meta_info.template.json').read_text());meta.update(draft_id=project_id,draft_name=NAME,tm_duration=DURATION,draft_cover='draft_cover.jpg',draft_fold_path='',draft_root_path='',tm_draft_create=now,tm_draft_modified=now)
 payloads={}
 nested_refs=[]
 # Give every embedded subdraft its own unambiguous file path. Do not reuse the
 # source's generic subdraft/draft_content.json path for different compositions.
 def synchronize(node):
  for mat in node['materials'].get('drafts',[]):
   child=mat.get('draft')
   if not isinstance(child,dict):continue
   synchronize(child)
   folder='subdraft/'+child['id']
   mat['draft_file_path']=folder+'/draft_content.json'
   mat['draft_config_path']=folder+'/sub_draft_config.json'
   mat['draft_cover_path']=''
   payloads[folder+'/draft_content.json']=encode(child)
   payloads[folder+'/draft_info.json']=encode(child)
   cfg={'audio_path':'','cover_height':1080,'cover_path':'draft_cover.jpg','cover_width':1920,'create_time':now//1000000,'draft_json_file':'draft_content.json','id':child['id'],'import_time_ms':now//1000,'is_from_multi_timeline':False,'is_from_sub_draft':True,'material_color_tag':'','name':child.get('name',''),'project_id':child['id'],'rough_cut_duration':child.get('duration',0),'rough_cut_start':0,'source':'timeline','type':'video'}
   payloads[folder+'/sub_draft_config.json']=encode(cfg)
   nested_refs.append({'draft_id':child['id'],'material_id':mat['id'],'file':mat['draft_file_path']})
 synchronize(draft);stats['nested_drafts']=len(nested_refs)
 root_bytes=encode(draft)
 for name in ['draft_content.json','draft_content.json.bak','draft_info.json',f'Timelines/{timeline_id}/draft_content.json',f'Timelines/{timeline_id}/draft_info.json',f'Timelines/{timeline_id}/template.json']:
  payloads[name]=root_bytes
 payloads['draft_meta_info.json']=encode(meta);payloads['Timelines/project.json']=encode(project)
 for entry in original.entries:
  if entry.name.startswith('Timelines/') and entry.name.endswith('/draft_content.json.bak'):
   payloads[entry.name]=root_bytes
  if entry.name.endswith('draft_meta_info.json.bak'):
   payloads[entry.name]=encode(meta)

 payloads['draft_agency_info.json']=encode({'marterial':[]})
 payloads['draft_cover.jpg']=ROOT/'added-media/draft_cover.jpg'
 payloads['materials/audio/1008-original-mix.wav']=ROOT/'added-media/1008-original-mix.wav'
 payloads['materials/fonts/1008-SourceHanSansCN.ttf']=ROOT/'added-media/1008-SourceHanSansCN.ttf'
 for entry in original.entries:
  if entry.name.endswith('.bak') and entry.name[:-4] in payloads:
   payloads[entry.name]=payloads[entry.name[:-4]]

 # Remove obsolete encrypted/UI history and all stale separately stored
 # subdraft files. Each reachable embedded draft is written above instead.
 removals=set()
 for entry in original.entries:
  n=entry.name
  if n in payloads:continue
  if (n.startswith(('deepagent/','common_attachment/')) or '/common_attachment/' in n
      or n in ['crypto_key_store.dat','crypto_key_store.dat.bak','draft_virtual_store.json','key_value.json','draft.extra','agent_adoption_ledger.db']
      or n.endswith(('attachment_editing.json','attachment_pc_common.json'))
      or (n.startswith('subdraft/') and n.endswith(('draft_content.json','draft_content.json.bak','draft_info.json','sub_draft_config.json')))):
   removals.add(n)
 bundle=ROOT/'package';bundle.mkdir(exist_ok=True)
 raw=ROOT/'generated-json';raw.mkdir(exist_ok=True)
 for name,value in payloads.items():
  if isinstance(value,bytes):
   p=raw/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(value)
 report={'project_name':NAME,'project_id':project_id,'timeline_id':timeline_id,'fps':30,'duration_us':DURATION,'frame_count':12703,'text_materials':len(text['materials_texts']),'text_segments':sum(len(t['segments']) for t in text['tracks']),'root_tracks':len(draft['tracks']),'original_archive_sha256':sha(SOURCE),'waveform_source_sha256':sha(ROOT/'added-media/1008-original-mix.wav'),'font_sha256':sha(ROOT/'added-media/1008-SourceHanSansCN.ttf'),'native_client_import_tested':False,'native_client_render_tested':False,'draft_storage':'new plaintext Jianying JSON derived from original readable native template; not encryption re-creation','changes':stats,'nested_references':nested_refs,'removed_stale_entries':sorted(removals)}
 (ROOT/'verification/export-build.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n')
 if not args.skip_archives:
  replacements={k:v for k,v in payloads.items() if k in original.by_name};additions={k:v for k,v in payloads.items() if k not in original.by_name}
  print('Writing native JY container...',flush=True)
  result=repack(original,bundle/'1008-v5-editable.jypack',replacements=replacements,additions=additions,removals=removals,signature='JY',overwrite=args.overwrite)
  report['jypack']=result
  (ROOT/'verification/export-build.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n')
  print(json.dumps(result,ensure_ascii=False),flush=True)
 print(json.dumps({'generated':len(payloads),'root_texts':len(draft['materials']['texts']),'changes':stats},ensure_ascii=False),flush=True)

if __name__=='__main__':main()
