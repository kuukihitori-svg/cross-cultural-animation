"""Copy the frozen, accepted subset to a standalone delivery; never regrade."""
from __future__ import annotations

import argparse
import copy
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import posixpath
import shutil

ROOT = Path(__file__).resolve().parents[1]
LIB = ROOT / '丽兹素材库'
TARGET = LIB / '统一校色/v1'
DEST = Path('D:/丽兹校色任务/02_连转与折返/完成结果_20261008')
GROUP_IDS = {'LZ017','LZ020','LZ028','LZ036','LZ043'}
WORK = ROOT / '任务拆分暂存/第02组完成交付'
PLAN = WORK / 'copy_plan.json'


def read(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))


def dump(obj):
    return json.dumps(obj, ensure_ascii=False, indent=2) + '\n'


def sha(path):
    with path.open('rb') as handle:
        return hashlib.file_digest(handle, 'sha256').hexdigest()


def require(ok, message):
    if not ok:
        raise ValueError(message)


def viewer_clip(asset, metadata, review, metadata_sha256):
    """Build the offline viewer from the same accepted files being packaged."""
    cid = asset['id']
    return {'id': cid, 'short_name': asset['short_name'], 'summary': asset['summary'],
            'reusable_tags': asset['reusable_tags'], 'notes': asset['quality_notes'],
            'frame_count': metadata['frame_count'], 'duration_sec': asset['duration_sec'],
            'frames': [{'frame': f['frame'], 'time_sec': f['time_sec']} for f in metadata['frames']],
            'crop': metadata['fixed_crop_bbox'], 'original_directory': f'../../人物透明序列/{cid}',
            'rgba_directory': f'人物透明序列/{cid}',
            'metadata': f'人物透明序列/{cid}/metadata.json', 'metadata_sha256': metadata_sha256,
            'alpha_video': metadata['alpha_video'], 'comparison_video': metadata['comparison_video'],
            'skirt_mask_directory': f'裙子蒙版/{cid}', 'manual_review': metadata['manual_review_path'],
            'generation': metadata['generation'], 'review_pages': review['pages']}


def validate_viewer_files(viewer, available):
    """Check every runtime link against the future package, without copying it."""
    base = TARGET.relative_to(ROOT).as_posix()

    def exists(relative):
        require(not Path(relative).is_absolute(), f'Absolute viewer link: {relative}')
        resolved = posixpath.normpath(base + '/' + relative.replace('\\', '/'))
        require(resolved in available, f'Viewer file is not packaged: {relative}')

    exists(viewer['reference'])
    for relative in ('../../../使用说明.txt', '../../../已完成片段清单.txt',
                     '../../../兼用卡与衔接说明.txt', '校色索引.json', '../../索引/transitions.json'):
        exists(relative)
    for clip in viewer['clips']:
        for key in ('metadata', 'alpha_video', 'comparison_video', 'manual_review'):
            exists(clip[key])
        exists(clip['skirt_mask_directory'] + '/frame_000001.png')
        for frame in clip['frames']:
            name = f"frame_{frame['frame']:06d}.png"
            for key in ('original_directory', 'rgba_directory'):
                exists(clip[key] + '/' + name)
        for page in clip['review_pages']:
            exists(page['path'])


def prepare():
    require(not DEST.exists(), f'Destination already exists: {DEST}')
    progress_bytes = (TARGET / '审阅/处理进度.json').read_bytes()
    progress = json.loads(progress_bytes.decode('utf-8-sig'))
    passed = [r for r in progress['passed_clips'] if r['id'] in GROUP_IDS]
    ids = {r['id'] for r in passed}
    require(len(passed) == 5 and ids == GROUP_IDS and sum(r['frame_count'] for r in passed) == 605,
            'Expected the frozen 5 clips / 605 frames')
    catalog = read(LIB / '索引/assets.json')
    source_manifest = read(LIB / '索引/manifest.json')
    sources = {r['id']: r for r in source_manifest['clips']}
    assets = {r['id']: r for r in catalog['assets']}
    # The main-library viewer can intentionally remain an older accepted snapshot.
    # Build this standalone subset directly from the records verified below.
    viewer = {'schema_version': 1, 'clip_count': 5, 'frame_count': 605,
              'expected_clip_count': 5, 'expected_frame_count': 605,
              'reference': '参考/原始四视图.png', 'source_catalog_sha256': sha(LIB / '索引/assets.json'),
              'clips': []}
    entries = {}
    generated = {}

    def add(path, expected=None, relative=None):
        path = path.resolve()
        require(path.is_relative_to(ROOT) and path.is_file(), f'Invalid source: {path}')
        rel = relative or path.relative_to(ROOT).as_posix()
        require(not Path(rel).is_absolute() and '..' not in Path(rel).parts, f'Invalid destination: {rel}')
        if rel in entries:
            old = entries[rel]
            require(old['source'] == str(path), f'Conflicting source: {rel}')
            if expected:
                require(not old['sha256'] or old['sha256'] == expected, f'Conflicting binding: {rel}')
                old['sha256'] = expected
            return
        entries[rel] = {'source': str(path), 'path': rel, 'sha256': expected, 'bytes': path.stat().st_size}

    def textfile(rel, text):
        require(rel not in entries, f'Duplicate generated file: {rel}')
        generated[rel] = text

    clip_records = []
    for record in sorted(passed, key=lambda r: r['id']):
        cid = record['id']
        mp = TARGET / '人物透明序列' / cid / 'metadata.json'
        m = read(mp)
        add(mp, record['metadata_sha256'])
        count = record['frame_count']
        frame_ids = list(range(1, count + 1))
        require(m['frame_count'] == count and [f['frame'] for f in m['frames']] == frame_ids, f'{cid}: frame coverage')
        manual_path = TARGET / m['manual_review_path']
        manual = read(manual_path)
        add(manual_path, record.get('manual_review_sha256'))
        require(manual['status'] == 'passed' and manual['reviewed_frames'] == frame_ids
                and not manual.get('unresolved_issues')
                and manual['metadata_sha256'] == record['metadata_sha256'], f'{cid}: acceptance')
        review_path = TARGET / '审阅/全帧' / cid / 'manifest.json'
        review = read(review_path)
        add(review_path, manual['review_manifest_sha256'])
        require(review['sample_metadata_sha256'] == record['metadata_sha256'], f'{cid}: stale review')
        require([f['frame'] for f in review['frames']] == frame_ids, f'{cid}: review coverage')
        for a, b in zip(review['frames'], m['frames']):
            require(all(a[k] == b[k] for k in ('source_rgba_sha256', 'output_rgba_sha256', 'masks_sha256')),
                    f'{cid}: review frame binding')
        for view in ('whole', 'head', 'upper', 'lower'):
            coverage = []
            for page in review['pages']:
                if page['view'] == view:
                    coverage.extend(range(page['start_frame'], page['end_frame'] + 1))
                    add(TARGET / page['path'], page['sha256'])
            require(coverage == frame_ids, f'{cid}: {view} pages incomplete')
        if m['generation'] != 'reuse_user_confirmed_v4':
            require({(p['path'], p['sha256']) for p in manual['viewed_pages']} ==
                    {(p['path'], p['sha256']) for p in review['pages']}, f'{cid}: viewed pages differ')
        for ev in manual.get('evidence', []):
            if 'path' in ev and 'sha256' in ev:
                add(TARGET / ev['path'], ev['sha256'])
        for ev in manual.get('prior_evidence', []):
            add(LIB / ev['path'], ev['sha256'])
        if record['id'] in GROUP_IDS and record.get('strict_audit_path'):
            add(TARGET / record['strict_audit_path'], record['strict_audit_sha256'])
        if m.get('approved_v4_metadata_path'):
            add(LIB / m['approved_v4_metadata_path'], m['approved_v4_metadata_sha256'])
        if m.get('config_path'):
            add(TARGET / m['config_path'], m['config_sha256'])
        for engine in m['engine_snapshot']['files']:
            add(TARGET / engine['path'], engine['sha256'])
        add(TARGET / '参考/原始四视图.png', m['reference_sha256'])
        add(TARGET / '参考/色彩锚点.json', m['palette_sha256'])
        add(LIB / '人物透明序列' / cid / 'metadata.json', m['source_metadata_sha256'])
        add(LIB / sources[cid]['original_path'], m['source_video_sha256'])
        for key in ('alpha_video', 'comparison_video'):
            add(TARGET / m[key])
        for f in m['frames']:
            name = f"frame_{f['frame']:06d}.png"
            add(mp.parent / name, f['output_rgba_sha256'])
            add(LIB / '人物透明序列' / cid / name, f['source_rgba_sha256'])
            for folder, expected in f['masks_sha256'].items():
                add(TARGET / folder / cid / name, expected)
        a = assets[cid]
        require(a['frame_count'] == count == sources[cid]['frame_count'], f'{cid}: catalog frame count differs')
        viewer['clips'].append(viewer_clip(a, m, review, record['metadata_sha256']))
        keys = ('id', 'short_name', 'summary', 'reusable_tags', 'reusable_rating', 'action_segments',
                'loop_rating', 'loop_reason', 'quality_notes', 'source_quality_notes', 'transparent_quality_notes',
                'start_pose', 'end_pose', 'facing_start', 'facing_end', 'frame_count', 'duration_sec', 'transform')
        compact = {k: a[k] for k in keys if k in a}
        compact.update({'release_status': 'reviewed_and_frozen',
                        'corrected_sequence': f'统一校色/v1/人物透明序列/{cid}',
                        'corrected_metadata': f'统一校色/v1/人物透明序列/{cid}/metadata.json',
                        'metadata_sha256': record['metadata_sha256'],
                        'alpha_video': '统一校色/v1/' + m['alpha_video'],
                        'comparison_video': '统一校色/v1/' + m['comparison_video'],
                        'manual_review': '统一校色/v1/' + m['manual_review_path']})
        clip_records.append(compact)
        print(f'Gathered {cid}: {count} accepted frames', flush=True)

    transitions = read(LIB / '索引/transitions.json')
    subset = {k: copy.deepcopy(v) for k, v in transitions.items() if k not in ('coverage', 'loops', 'transitions', 'priority_chains')}
    subset['loops'] = [x for x in transitions['loops'] if x['id'] in ids]
    subset['transitions'] = [x for x in transitions['transitions'] if x['source'] in ids and x['target'] in ids]
    subset['priority_chains'] = [x for x in transitions['priority_chains'] if set(x['ids']) <= ids]
    subset['coverage'] = {'packaged_clip_count': len(ids), 'loop_annotation_count': len(subset['loops']),
                          'cross_clip_annotation_count': len(subset['transitions']), 'exhaustive_pair_review': False,
                          'basis': '仅筛选原有端点审阅中双方均已完成校色的条目；本次整理没有重新验证拼接成片。'}
    subset['packaging_note'] = '原有外观分组和端点判断源于校色前素材；局部 RGB 校色未改变几何。调用时以本包校色素材核对姿态、速度和服装结构，不能将白裙视为结构差异已消除。历史对照页可能出现未交付的其他片段。'
    for edge in subset['loops'] + subset['transitions']:
        for key in ('comparison_path', 'pose_comparison_path'):
            if edge.get(key):
                add(LIB / edge[key])
        if edge.get('normalized_alignment', {}).get('comparison_path'):
            add(LIB / edge['normalized_alignment']['comparison_path'])
    textfile('丽兹素材库/索引/transitions.json', dump(subset))
    textfile('丽兹素材库/索引/assets.json', dump({'schema_version': 'completed_delivery_1', 'clip_count': len(ids),
             'frame_count': 605, 'common_canvas_size': catalog['common_canvas_size'],
             'character_reference_height_px': catalog['character_reference_height_px'],
             'path_base': '丽兹素材库', 'assets': clip_records}))

    # Original catalog bytes are retained separately, never exposed as delivered assets.
    for file in ('assets.json', 'transitions.json', 'manifest.json'):
        add(LIB / '索引' / file, relative='来源记录/原库索引/' + file)
    # Other groups can update shared progress while this subset is copied.
    WORK.mkdir(parents=True, exist_ok=True)
    progress_snapshot = WORK / '验收时进度快照.json'
    progress_snapshot.write_bytes(progress_bytes)
    add(progress_snapshot, relative='来源记录/停止时处理进度.json')
    textfile('已完成片段清单.json', dump({'status': 'accepted_subset', 'clip_count': 5, 'frame_count': 605,
             'source_total_clips': 44, 'source_total_frames': 5204,
             'acceptance_basis': '来源记录/停止时处理进度.json + 各片段人工复核记录及绑定哈希',
             'clips': clip_records}))
    lines = ['丽兹已完成素材：5 段，605 帧', '', '编号\t简短名称\t帧数\t兼用标签']
    for a in clip_records:
        lines.append(f"{a['id']}\t{a['short_name']}\t{a['frame_count']}\t{'、'.join(a.get('reusable_tags', []))}")
    textfile('已完成片段清单.txt', '\n'.join(lines) + '\n')
    details = ['兼用卡与衔接标注', '', '以下沿用原有逐帧动作标注和端点核对记录。帧号从 1 开始。',
               '兼用卡适合截取重复调用；“适合兼用”不等于整段可以无缝循环。',
               '衔接只列双方均在本包的已有候选；平移量只用于整段脚位对齐，还需复查接点姿势、速度和整段出画。', '']
    loops = {x['id']: x for x in subset['loops']}
    for a in clip_records:
        details += [f"{a['id']} {a['short_name']}", a['summary'],
                    '兼用标签：' + '、'.join(a.get('reusable_tags', [])),
                    '兼用评级：' + str(a.get('reusable_rating', '未标注'))]
        for seg in a.get('action_segments', []):
            details.append(f"  第 {seg['start_frame']}–{seg['end_frame']} 帧：{seg['description']}；兼用：{seg.get('reuse_suitable', '未标注')}")
        loop = loops.get(a['id'], {})
        details.append(f"整段循环：{loop.get('rating', '未标注')}。{loop.get('reason', '')}")
        details += ['源片注意：' + str(n) for n in a.get('quality_notes', [])]
        details.append('')
    details += [f"已记录的跨片衔接：{len(subset['transitions'])} 组", '']
    for e in subset['transitions']:
        details += [f"{e['source']} 第 {e['source_frame']} 帧 → {e['target']} 第 {e['target_frame']} 帧：{e['rating']}",
                    e['reason'], '目标整段平移量 (x,y)：' + str(e.get('normalized_alignment', {}).get('target_translation_delta_px', '未标注')), '']
    textfile('兼用卡与衔接说明.txt', '\n'.join(details))
    textfile('使用说明.txt', '''丽兹已完成素材交付包

打开方式：双击根目录 index.html，在浏览器中选编号或搜索动作。
本包包含已验收的 5 段、605 帧；全库原有 44 段，其他组不在本次交付范围。
本次交付第02组：LZ017、LZ020、LZ028、LZ036、LZ043。

可直接使用的最终素材：
丽兹素材库/统一校色/v1/人物透明序列/片段编号/frame_000001.png：校色后透明 PNG。
丽兹素材库/统一校色/v1/视频/*_校色.webm：透明视频。
丽兹素材库/统一校色/v1/视频/*_对照.mp4：左原版、右校色的对照预览，不是透明成品。
丽兹素材库/人物透明序列：校色前透明素材，供入口左右对照。
丽兹素材库/原始视频：保留原片，供查证。

编号、动作名称、兼用标签见“已完成片段清单.txt”；动作分段和衔接建议见“兼用卡与衔接说明.txt”。
部分短名称或外观标签沿用原片记录，不表示校色后仍有金色裙纹。
PNG 与蒙版保留共同画布 1792×1216、840 像素直立基准和每个片段的固定变换。
保留原动作中自然弯腰、跳跃和移动，不逐帧重新缩放人物。精准合成优先使用 PNG 与 metadata.json 的逐帧时间。

复核记录：丽兹素材库/统一校色/v1/审阅。全部帧对照包含全身、头部、上部和下部。
验收依据为“已完成片段清单.json”与每段“审阅/人工复核”记录；原始 metadata 保持原字节，
其中导出时的 pending 字段未追写，不能单独用于判断验收状态。
蒙版、材质标注、参考图和冻结算法也已随包保存。此包用于调用与复查，不含完整开发环境。
历史元数据中的缓存、源工作目录或其他版本路径是来源记录；运行预览所需文件均在本包内。
“来源记录/原库索引”保留全库的历史索引，用于哈希追溯，不代表其中 44 段都已交付。

本包为独立文件副本，移动整个文件夹仍可使用。请保留相对目录，勿仅移动 index.html。
“文件校验清单.json”和“交付核验.json”记录本次复制的 SHA-256 一致性。
''')
    textfile('V4处理方式说明.txt', '''处理原则与文件位置

以用户确认的 v4 为基准，只修改局部 RGB；不重绘动作、不改变 alpha、画布和逐帧时间。
裙布改为白色与淡紫阴影，保留真实褶皱几何和暗线，单独清除金色装饰的颜色及亮度边缘。
衣摆采用连续亚像素边界；袖口、裸腿、手套和靴筒分别建保护区域，非裙保护优先于裙布补盖。
独立材质关键帧与直接光流注册减少递归漂移。逐帧源图、全身、腰部及上下部近景参与复查。
共同画布 1792×1216，直立参考高 840 像素；每段固定变换，保留动作内自然尺度变化。

最终蒙版：丽兹素材库/统一校色/v1 下各“蒙版”目录。
材质标注：同目录“材质标注”。冻结算法：同目录“算法快照”。原始四视图及色彩锚点：“参考”。
每段 metadata 绑定对应算法版本、标注、逐帧像素与蒙版哈希，不用其他快照替换它。
第02组延用用户确认的 v4 原则，各片段使用独立逐帧材质边界与复核记录。
初始交接快照、v4样片及开发工具保留在上级任务目录；本完成包另存最终结果。
最终验收与来源生成缺陷说明见每段人工复核记录。原片已有裁切或造型变化不会通过校色补画。
''')

    viewer.update({'status': 'accepted_subset', 'generated_at': datetime.now(timezone.utc).isoformat(),
                   'note': '已验收的 5 段独立交付包；不含未完成片段。'})
    viewer.pop('handoff_report', None)
    viewer.pop('pending_clips', None)
    from render_colour_library import HTML
    html = HTML.replace('<title>丽兹 · 统一校色素材库</title>', '<title>丽兹 · 已完成 5 段</title>')
    html = html.replace('<h1>统一校色素材库</h1>', '<h1>丽兹已完成素材 · 5 段</h1>')
    html = html.replace('<a href="../../index.html">返回完整素材入口</a>',
                        '<a href="../../../使用说明.txt">使用说明</a> · <a href="../../../已完成片段清单.txt">片段清单</a> · <a href="../../../兼用卡与衔接说明.txt">兼用与衔接</a>')
    html = '\n'.join("el('status').textContent=`已验收 ${data.clip_count} 段 · ${data.frame_count.toLocaleString()} 帧，为第02组完成结果。其他组不在本包内。`;" if line.startswith("el('status').textContent=") else line for line in html.splitlines())
    html = html.replace('__DATA__', json.dumps(viewer, ensure_ascii=False).replace('</', '<\\/'))
    textfile('丽兹素材库/统一校色/v1/校色索引.json', dump(viewer))
    textfile('丽兹素材库/统一校色/v1/index.html', html)
    textfile('index.html', html.replace('<head>', '<head><base href="丽兹素材库/统一校色/v1/">', 1))
    validate_viewer_files(viewer, set(entries) | set(generated))

    # Check all sources once, including every accepted frame and every bound mask.
    def inspect(entry):
        actual = sha(Path(entry['source']))
        require(not entry['sha256'] or actual == entry['sha256'], f"Source hash mismatch: {entry['path']}")
        entry['sha256'] = actual
        return entry

    print(f'Validating {len(entries)} source files...', flush=True)
    with ThreadPoolExecutor(max_workers=8) as pool:
        for n, future in enumerate(as_completed([pool.submit(inspect, e) for e in entries.values()]), 1):
            future.result()
            if n % 2000 == 0:
                print(f'Source verified {n}/{len(entries)}', flush=True)
    plan = {'destination': str(DEST), 'clip_count': 5, 'frame_count': 605,
            'ids': sorted(ids), 'created_at': datetime.now(timezone.utc).isoformat(),
            'files': sorted(entries.values(), key=lambda e: e['path']), 'generated': generated,
            'source_bytes': sum(e['bytes'] for e in entries.values())}
    plan['generated']['完成说明.txt'] = '第02组5段605帧的最终校色结果。双击 index.html 查看。初始任务快照保留在上级目录；本包为新的独立副本。各段验收状态以人工复核和严格像素核验为准，导出 metadata 的历史 pending 字段未追改。未做阶段GitHub上传。\n'
    finalize_generated(plan)
    WORK.mkdir(parents=True, exist_ok=True)
    PLAN.write_text(dump(plan), encoding='utf-8')
    print(dump({k: plan[k] for k in ('destination', 'clip_count', 'frame_count', 'source_bytes')}), flush=True)
    print(f'Plan saved: {PLAN}', flush=True)


def finalize_generated(plan):
    """Make original appearance labels explicit and expose reusable frame ranges."""
    generated = plan['generated']
    for path in list(generated):
        generated[path] = generated[path].replace('蓝金裙外观组', '原片蓝金裙外观（已校色）')
    assets = json.loads(generated['丽兹素材库/索引/assets.json'])['assets']
    cards = []
    for clip in assets:
        for segment in clip.get('action_segments', []):
            if segment.get('reuse_suitable') is True:
                require(1 <= segment['start_frame'] <= segment['end_frame'] <= clip['frame_count'],
                        f"Invalid reusable frame range: {clip['id']}")
                cards.append({'clip_id': clip['id'], 'short_name': clip['short_name'],
                              'corrected_sequence': '丽兹素材库/' + clip['corrected_sequence'],
                              'alpha_video': '丽兹素材库/' + clip['alpha_video'], **segment})
    require(all(c['clip_id'] in GROUP_IDS for c in cards), 'Unexpected reusable clip')
    generated['兼用卡索引.json'] = dump({'schema_version': 1, 'count': len(cards),
        'frame_numbering': 'one_based_inclusive',
        'note': '沿用原有逐帧动作审阅的适合兼用片段，路径指向当前校色结果。兼用不等于可无缝循环。', 'cards': cards})


def collect_manual_evidence(entries, manual, visited=None, reference_notes=None):
    """Follow SHA-bound work evidence JSONs to their portable review images.

    Current formal pages are bound separately by the final manual/strict audit.
    Earlier work records can cite older hashes at those same formal page paths;
    keep these historical citations without substituting them for current pages.
    """
    visited = set() if visited is None else visited
    reference_notes = [] if reference_notes is None else reference_notes
    review_root = (TARGET / '审阅').resolve()
    work_root = (review_root / '人工复核工作').resolve()
    formal_root = (review_root / '全帧').resolve()

    def walk(value, document=None):
        if isinstance(value, list):
            for item in value:
                walk(item, document)
        elif isinstance(value, dict):
            if isinstance(value.get('path'), str) and value.get('sha256'):
                relative, expected = value['path'], value['sha256']
                root = LIB if relative.replace('\\', '/').startswith('校色样片/') else TARGET
                path = (root / relative).resolve()
                reason = None
                if '.cache' in path.parts:
                    reason = 'historical_cache_reference_excluded'
                elif document is not None and not path.is_relative_to(review_root):
                    reason = 'outside_portable_review_scope'
                elif document is not None and path.is_relative_to(formal_root):
                    reason = 'formal_pages_bound_by_current_manual_and_strict_audit'
                if reason:
                    reference_notes.append({'document': document, 'path': relative,
                                            'sha256': expected, 'reason': reason})
                else:
                    require(path.is_relative_to(ROOT) and path.is_file(), f'Missing manual evidence: {path}')
                    key = path.relative_to(ROOT).as_posix()
                    if key not in entries:
                        require(sha(path) == expected, f'Changed manual evidence: {path}')
                        entries[key] = {'source': str(path), 'path': key, 'sha256': expected,
                                        'bytes': path.stat().st_size}
                    else:
                        require(entries[key]['sha256'] == expected, f'Evidence binding differs: {path}')
                    if path.suffix.lower() == '.json' and path.is_relative_to(work_root):
                        binding = (str(path), expected)
                        if binding not in visited:
                            # A plan may have been prepared before this call; verify
                            # the exact bytes again before following their references.
                            require(sha(path) == expected, f'Changed evidence JSON: {path}')
                            visited.add(binding)
                            walk(read(path), key)
            for child in value.values():
                if isinstance(child, (list, dict)):
                    walk(child, document)

    walk(manual)
    return visited, reference_notes


def finalize_acceptance(plan):
    """Bind videos and manual reviews to the existing passed audit records."""
    entries = {e['path']: e for e in plan['files']}
    summary_path = TARGET / '审阅/交接/已验收核验汇总.json'
    summary = read(summary_path)
    require(summary['status'] == 'passed', 'Original audit summary must have passed')
    audits = {}
    for record in read(TARGET / '审阅/处理进度.json')['passed_clips']:
        if record['id'] in GROUP_IDS and record.get('strict_audit_path'):
            path = TARGET / record['strict_audit_path']
            require(sha(path) == record['strict_audit_sha256'], 'Changed strict audit')
            strict = read(path)
            require(strict['status'] == 'passed', 'Strict audit did not pass')
            audits.update({r['id']: r for r in strict['clips']})
    require(set(audits) == set(plan['ids']), 'Audit coverage differs from delivered IDs')
    visited_evidence, reference_notes = set(), []
    for cid, audit in audits.items():
        require(audit['status'] == 'passed', f'{cid}: audit not passed')
        bindings = [(audit['metadata_path'], audit['metadata_sha256']),
                    (audit['manual_review_path'], audit['manual_review_sha256']),
                    (audit['review_manifest_path'], audit['review_manifest_sha256'])]
        bindings += [(v['path'], v['sha256']) for v in audit['videos'].values()]
        for relative, expected in bindings:
            key = (TARGET / relative).relative_to(ROOT).as_posix()
            require(key in entries and entries[key]['sha256'] == expected,
                    f'{cid}: accepted audit binding differs: {relative}')
        # Some formal manual records store video evidence in named fields,
        # rather than in their general evidence[] array.
        collect_manual_evidence(entries, read(TARGET / audit['manual_review_path']),
                                visited_evidence, reference_notes)
    relative = '来源记录/初始全库核验汇总.json'
    entries[relative] = {'source': str(summary_path), 'path': relative,
                         'sha256': sha(summary_path), 'bytes': summary_path.stat().st_size}
    plan['files'] = sorted(entries.values(), key=lambda e: e['path'])
    plan['source_bytes'] = sum(e['bytes'] for e in plan['files'])
    plan['acceptance_audit_bound_clip_count'] = len(audits)
    plan['portable_evidence_json_count'] = len(visited_evidence)
    plan['evidence_reference_notes'] = reference_notes
    plan.setdefault('generated', {})['来源记录/审阅证据引用说明.json'] = dump({
        'portable_work_evidence_json_count': len(visited_evidence),
        'note': '已按绑定SHA递归收集非缓存审阅图与工作证据JSON。历史缓存和范围外引用保留为来源；正式全帧页按最终人工复核及strict核验绑定，旧证据中的同路径旧哈希不替换当前正式页。',
        'historical_or_separately_bound_references': reference_notes})


def deliver():
    plan = read(PLAN)
    finalize_generated(plan)
    finalize_acceptance(plan)
    destination = Path(plan['destination']).resolve()
    require(destination == DEST.resolve() and destination.parent == Path('D:/丽兹校色任务/02_连转与折返').resolve(), 'Unexpected destination')
    require(not destination.exists(), f'Destination already exists: {destination}')
    require(shutil.disk_usage(destination.parent).free > plan['source_bytes'] + 2 * 1024**3, 'Insufficient disk space')
    all_paths = [e['path'] for e in plan['files']] + list(plan['generated'])
    for rel in all_paths:
        require(not Path(rel).is_absolute() and '..' not in Path(rel).parts, f'Unsafe destination: {rel}')
    for e in plan['files']:
        require(Path(e['source']).is_relative_to(ROOT) and '..' not in Path(e['source']).parts, 'Unsafe source')
    print(f'Creating independent delivery at {destination}', flush=True)
    destination.mkdir()
    for parent in sorted({str((destination / rel).parent) for rel in all_paths}):
        Path(parent).mkdir(parents=True, exist_ok=True)

    def copy_one(entry):
        out = destination / entry['path']
        shutil.copy2(entry['source'], out)
        require(out.stat().st_size == entry['bytes'] and sha(out) == entry['sha256'],
                f"Copy verification failed: {entry['path']}")
        return {k: entry[k] for k in ('path', 'bytes', 'sha256')}

    copied = []
    with ThreadPoolExecutor(max_workers=8) as pool:
        futures = [pool.submit(copy_one, e) for e in plan['files']]
        for n, future in enumerate(as_completed(futures), 1):
            copied.append(future.result())
            if n % 2000 == 0:
                print(f'Copied and SHA-256 verified {n}/{len(futures)}', flush=True)
    for rel, text in plan['generated'].items():
        out = destination / rel
        payload = text.encode('utf-8')
        out.write_bytes(payload)
        expected = hashlib.sha256(payload).hexdigest()
        require(sha(out) == expected, f'Generated-file verification failed: {rel}')
        copied.append({'path': rel, 'bytes': len(payload), 'sha256': expected})
    copied.sort(key=lambda e: e['path'])
    manifest = {'algorithm': 'SHA-256', 'files': copied,
                'note': '本清单不对自身及最终交付核验记录做递归哈希。'}
    manifest_path = destination / '文件校验清单.json'
    manifest_path.write_text(dump(manifest), encoding='utf-8')
    report = {'status': 'passed', 'scope': 'accepted_subset_copy_integrity',
              'destination': str(destination), 'verified_at': datetime.now(timezone.utc).isoformat(),
              'clip_count': 5, 'frame_count': 605, 'ids': plan['ids'],
              'verified_file_count': len(copied), 'verified_bytes': sum(e['bytes'] for e in copied),
              'file_manifest_sha256': sha(manifest_path), 'source_byte_identical': True,
              'acceptance_audit_bound_clip_count': plan['acceptance_audit_bound_clip_count'],
              'note': '本次核验为成果整理和复制完整性核验；沿用已通过的全帧人工复核，无新增校色。'}
    for path in (destination / '交付核验.json', WORK / '交付核验.json'):
        path.write_text(dump(report), encoding='utf-8')
    print(dump(report), flush=True)


if __name__ == '__main__':
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--deliver', action='store_true')
    ap.add_argument('--finalize-plan', action='store_true')
    args = ap.parse_args()
    if args.finalize_plan:
        plan = read(PLAN)
        finalize_generated(plan)
        finalize_acceptance(plan)
        PLAN.write_text(dump(plan), encoding='utf-8')
        print(f"Plan finalized: {len(plan['files'])} source files; 5 accepted audits bound.", flush=True)
    else:
        deliver() if args.deliver else prepare()
