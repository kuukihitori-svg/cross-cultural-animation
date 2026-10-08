"""第04组完成成果增量交付。默认只读预检；--execute 才新建目录并复制。"""
from __future__ import annotations

import argparse
import ast
import hashlib
import html
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import stat
import sys
from datetime import datetime, timezone

ROOT = Path(__file__).resolve().parent.parent
LIB = ROOT / '丽兹素材库'
TARGET = LIB / '统一校色/v1'
OLD_PACKAGE = Path('D:/丽兹校色任务/04_旋转与风裙')
IDS = ('LZ023', 'LZ032', 'LZ033', 'LZ034', 'LZ041')
NAMES = dict(zip(IDS, ('旋转举手', '托帽右移', '回旋探身', '跃起收势', '风起裙扬')))
VIEWS = ('whole', 'head', 'upper', 'lower')
MASKS = ('裙子蒙版', '上衣保护蒙版', '非裙保护蒙版', '原色保护蒙版', '应用蒙版')
SHA_RE = re.compile(r'[0-9a-f]{64}')
REGISTRATION_KEYS = ('id', 'frame_count', 'metadata_sha256', 'manual_review_sha256',
                     'strict_audit_path', 'strict_audit_sha256')
# Explicitly supplied review snapshots. Never search arbitrary files by digest or
# rewrite old review documents to point at the current revision.
ARCHIVE_INDEXES = (
    ('审阅/人工复核工作/LZ033_root_actual_v17/historical_file_map.json',
     '40170064be5be37eff22708d4dbddd03f3b15c5e30d319193bd984518b52092d'),
    ('审阅/人工复核工作/LZ033_root_actual_v17/snapshot_file_map.json',
     '24aef7e6b7b9e46389be2b3b85ce10d183b38dbda3d0469947278e8dd09f6b4d'),
    ('审阅/人工复核工作/LZ033_root_actual_v17/config_file_map.json',
     '155cf6676cf9d0c743a4c8ad9ef581f9dcf33ef597aadbdc9fe38550227ed2ee'),
)


def need(ok, message):
    if not ok:
        raise ValueError(message)


def read(path):
    return json.loads(Path(path).read_text(encoding='utf-8-sig'))


def sha(path):
    h = hashlib.sha256()
    with Path(path).open('rb') as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b''):
            h.update(chunk)
    return h.hexdigest()


def encoded(value):
    return (json.dumps(value, ensure_ascii=False, indent=2) + '\n').encode('utf-8')


def no_reparse(path):
    """Reject symlinks/junctions in every existing path component, including roots."""
    p = Path(os.path.abspath(path))
    for part in (p, *p.parents):
        if part.exists() or part.is_symlink():
            s = part.lstat()
            need(not stat.S_ISLNK(s.st_mode) and
                 not (getattr(s, 'st_file_attributes', 0) & 0x400),
                 f'禁止符号链接或 junction/reparse point: {part}')
    return p


def inside(path, root):
    p, r = no_reparse(path).resolve(), no_reparse(root).resolve()
    need(p == r or r in p.parents, f'路径越出允许目录: {p}')
    return p


def destination(name):
    need(bool(re.fullmatch(r'完成成果_[0-9]{8}T[0-9]{6}Z(?:_[A-Za-z0-9-]+)?', name)),
         '新目录名必须为 完成成果_YYYYMMDDTHHMMSSZ，可另附 _字母数字短横线 后缀')
    old = no_reparse(OLD_PACKAGE).resolve()
    need(old.is_dir(), f'原交接包不存在: {old}')
    scope = read(old / '任务范围.json')
    need(set(scope['ids']) == set(IDS), '原交接包范围不是第04组五段')
    dest = inside(old / name, old)
    need(dest.parent == old and not dest.exists(), f'只允许创建尚不存在的直接子目录: {dest}')
    return dest


class Selection:
    def __init__(self):
        self.files = {}
        self.link_map = []
        self.evidence_seen = set()
        self.progress_snapshot = None
        self.archive_lookup = None

    def add(self, path, expected=None):
        p = inside(path, ROOT)
        need(p.is_file(), f'缺少交付文件: {p}')
        rel = p.relative_to(ROOT).as_posix()
        if rel not in self.files:
            self.files[rel] = {'path': rel, 'bytes': p.stat().st_size, 'sha256': sha(p)}
        row = self.files[rel]
        if expected is not None:
            need(bool(SHA_RE.fullmatch(expected)) and row['sha256'] == expected,
                 f'SHA 绑定失效: {rel}，expected={expected}, actual={row["sha256"]}')
        return p

    def tree(self, directory):
        d = inside(directory, ROOT)
        need(d.is_dir(), f'缺少目录: {d}')
        for p in sorted(d.rglob('*')):
            no_reparse(p)
            if p.is_file():
                self.add(p)

    def ref_candidates(self, value, owner):
        """Normalize the documented project/library/target/record-relative forms."""
        need(isinstance(value, str) and bool(value), '证据路径必须是非空字符串')
        raw = Path(value.replace('\\', '/'))
        # Historical records use plain paths, not URLs. Reject traversal even if
        # a particular combination happens to end back inside the workspace.
        need('..' not in raw.parts, f'禁止证据路径中的父目录跳转: {value}')
        choices = [raw] if raw.is_absolute() else [ROOT/raw, TARGET/raw, LIB/raw, owner.parent/raw]
        return list(dict.fromkeys(inside(p, ROOT) for p in choices))

    def load_archive_indexes(self):
        if self.archive_lookup is not None:
            return
        lookup = {}
        for relative, index_sha in ARCHIVE_INDEXES:
            ip = self.add(TARGET/relative, index_sha)
            doc = read(ip)
            need(doc.get('clip_id') == 'LZ033' and isinstance(doc.get('records'), list),
                 f'归档索引结构错误: {ip}')
            for row in doc['records']:
                expected = row.get('sha256')
                need(isinstance(expected, str) and SHA_RE.fullmatch(expected), f'归档索引 SHA 错误: {ip}')
                # The supplied indexes declare project-relative archive paths.
                raw = Path(row['archived_path'].replace('\\', '/'))
                need('..' not in raw.parts, f'归档路径含父目录跳转: {raw}')
                archived = inside(raw if raw.is_absolute() else ROOT/raw, ROOT)
                # The immutable map is itself delivered unchanged. Include every
                # declared byte target so its 121-frame snapshot remains complete,
                # not just the few frames needed by the first resolving record.
                self.add(archived, expected)
                for reference in self.ref_candidates(row['reference'], ip):
                    key = (os.path.normcase(str(reference)), expected)
                    lookup.setdefault(key, []).append((archived, ip, index_sha))
        self.archive_lookup = lookup

    def resolve_ref(self, value, expected, owner, alternatives=()):
        """Use current bytes first, then explicit same-node or exact indexed archives."""
        need(isinstance(expected, str) and SHA_RE.fullmatch(expected), f'证据 SHA 无效: {value}')
        owner = inside(owner, ROOT)
        primary = self.ref_candidates(value, owner)
        candidates = []
        for v in (value, *alternatives):
            if isinstance(v, str) and v:
                candidates.extend((p, None, None) for p in self.ref_candidates(v, owner))
        tried = set()
        for pass_number in range(2):
            if pass_number == 1:
                self.load_archive_indexes()
                candidates = [entry for p in primary for entry in
                              self.archive_lookup.get((os.path.normcase(str(p)), expected), ())]
            for candidate, index, index_sha in candidates:
                p = inside(candidate, ROOT)
                if p in tried or not p.is_file():
                    continue
                tried.add(p)
                if sha(p) == expected:
                    self.add(p, expected)
                    link = {'record': owner.relative_to(ROOT).as_posix(),
                            'reference': value, 'sha256': expected,
                            'package_path': p.relative_to(ROOT).as_posix()}
                    if index:
                        link.update(archive_index_path=index.relative_to(ROOT).as_posix(),
                                    archive_index_sha256=index_sha)
                    self.link_map.append(link)
                    return p
        raise ValueError(f'证据引用缺失或 SHA 不一致: {owner.relative_to(ROOT)} -> {value}')

    def evidence(self, path):
        """Copy recursive explicit path+SHA evidence, not entire SAM/GPU caches."""
        p = self.add(path)
        if p in self.evidence_seen or p.suffix.lower() != '.json':
            return
        self.evidence_seen.add(p)
        data = read(p)
        # Video references are also checked explicitly with their per-frame bindings.
        if data.get('status') == 'passed_all_frame_video_checks':
            return

        def visit(node):
            if isinstance(node, list):
                for v in node:
                    visit(v)
            elif isinstance(node, dict):
                pairs = []
                if isinstance(node.get('path'), str) and SHA_RE.fullmatch(str(node.get('sha256', ''))):
                    pairs.append((node['path'], node['sha256'], [node.get('path_archived_path'), node.get('archived_path')]))
                if isinstance(node.get('reference'), str) and SHA_RE.fullmatch(str(node.get('sha256', ''))):
                    pairs.append((node['reference'], node['sha256'], [node.get('archived_path')]))
                for key, val in node.items():
                    if not isinstance(val, str) or key in ('path', 'reference', 'archived_path') or key.endswith('_archived_path'):
                        continue
                    base = key[:-5] if key.endswith('_path') else key
                    expected = node.get(base + '_sha256')
                    if SHA_RE.fullmatch(str(expected or '')) and ('/' in val or '\\' in val):
                        pairs.append((val, expected, [node.get(base+'_archived_path'),
                                                     node.get(key+'_archived_path')]))
                for ref, expected, alternatives in pairs:
                    child = self.resolve_ref(ref, expected, p, alternatives)
                    self.evidence(child)
                for v in node.values():
                    if isinstance(v, (dict, list)):
                        visit(v)
        visit(data)


def human_gate(cid, m, meta_sha):
    hp = TARGET / m['manual_review_path']
    h = read(hp)
    rp = TARGET / '审阅/全帧' / cid / 'manifest.json'
    r = read(rp)
    frames = list(range(1, 122))
    need(h.get('status') == 'passed' and not h.get('unresolved_issues'), f'{cid}: 人工复查尚未 passed')
    need(h.get('metadata_sha256') == meta_sha and h.get('review_manifest_sha256') == sha(rp),
         f'{cid}: 人工审阅绑定旧版本')
    need(h.get('reviewed_frames') == frames and r['sample_metadata_sha256'] == meta_sha,
         f'{cid}: 人工复查未覆盖当前121帧')
    need({(p['path'], p['sha256']) for p in h['viewed_pages']} ==
         {(p['path'], p['sha256']) for p in r['pages']}, f'{cid}: 正式审阅页不一致')
    for view in VIEWS:
        coverage = [n for p in r['pages'] if p['view'] == view
                    for n in range(p['start_frame'], p['end_frame'] + 1)]
        need(coverage == frames, f'{cid}: {view} 审阅帧不完整')
    return hp, h, rp, r


def tool_dependencies(selection, starts):
    """Copy only requested Python tools and their local static import closure."""
    queue = list(starts)
    seen = set()
    while queue:
        name = queue.pop()
        if name in seen:
            continue
        seen.add(name)
        p = selection.add(ROOT/'tools'/name)
        if p.suffix != '.py':
            continue
        for node in ast.walk(ast.parse(p.read_text(encoding='utf-8-sig'))):
            modules = ([node.module] if isinstance(node, ast.ImportFrom) and node.module
                       else [a.name for a in node.names] if isinstance(node, ast.Import) else [])
            for module in modules:
                local = module.split('.')[0] + '.py'
                if (ROOT/'tools'/local).is_file():
                    queue.append(local)


def registration_bindings(progress, ids=IDS):
    passed = {r['id']: r for r in progress['passed_clips']}
    missing = [cid for cid in ids if cid not in passed]
    need(not missing, '尚未登记验收，禁止交付: ' + ', '.join(missing))
    return [{key: passed[cid].get(key) for key in REGISTRATION_KEYS} for cid in ids]


def check_registration(report):
    current = registration_bindings(read(TARGET/'审阅/处理进度.json'), report.get('registration_ids', IDS))
    need(current == report['registration_bindings'], '第04组验收行的 metadata/manual/strict 绑定变化')
    if report.get('review_waived_by_user'):
        need(sha(ROOT/report['group_state_snapshot_path']) == report['group_state_snapshot_sha256'],
             '第04组自有完成状态在交付期间变化')


def preflight():
    progress_path = TARGET/'审阅/处理进度.json'
    progress_bytes = progress_path.read_bytes()
    progress_sha = hashlib.sha256(progress_bytes).hexdigest()
    progress = json.loads(progress_bytes.decode('utf-8-sig'))
    bindings = registration_bindings(progress)
    passed = {r['id']: r for r in progress['passed_clips']}
    selection = Selection()
    # Preserve these exact bytes as generated snapshot; other groups may append
    # accepted rows while this group is checked/copied. Never rehash this live file.
    selection.progress_snapshot = progress_bytes
    source_catalog = read(LIB/'索引/manifest.json')
    sources = {r['id']: r for r in source_catalog['clips']}
    clip_data, gate = [], []
    for cid in IDS:
        mp = TARGET/'人物透明序列'/cid/'metadata.json'
        meta_sha, m = sha(mp), read(mp)
        need(passed[cid]['metadata_sha256'] == meta_sha and passed[cid]['frame_count'] == 121,
             f'{cid}: 全局验收行不绑定当前121帧 metadata')
        need(m['frame_count'] == m['source_frame_count'] == 121, f'{cid}: 导出未完整')
        hp, h, rp, r = human_gate(cid, m, meta_sha)
        if passed[cid].get('manual_review_sha256'):
            need(passed[cid]['manual_review_sha256'] == sha(hp), f'{cid}: 验收行的人工证明过期')
        selection.add(mp, meta_sha)
        selection.add(LIB/'人物透明序列'/cid/'metadata.json', m['source_metadata_sha256'])
        selection.add(LIB/sources[cid]['original_path'], m['source_video_sha256'])
        selection.add(TARGET/m['config_path'], m['config_sha256'])
        selection.add(TARGET/'参考/原始四视图.png', m['reference_sha256'])
        selection.add(TARGET/'参考/色彩锚点.json', m['palette_sha256'])
        for engine in m['engine_snapshot']['files']:
            selection.add(TARGET/engine['path'], engine['sha256'])
        for f in m['frames']:
            n = f['frame']; name = f'frame_{n:06d}.png'
            selection.add(TARGET/'人物透明序列'/cid/name, f['output_rgba_sha256'])
            selection.add(LIB/'人物透明序列'/cid/name, f['source_rgba_sha256'])
            need(set(f['masks_sha256']) == set(MASKS), f'{cid} #{n}: 需要全部五类蒙版')
            for mask, expected in f['masks_sha256'].items():
                selection.add(TARGET/mask/cid/name, expected)
        selection.evidence(hp)
        selection.evidence(rp)
        # Include current independent native/view proofs even before manually linked.
        for ep in sorted((TARGET/'审阅/人工复核工作').glob(cid+'*.json')):
            e = read(ep)
            if e.get('metadata_sha256') == meta_sha and e.get('review_manifest_sha256') == sha(rp):
                selection.evidence(ep)
        vp = TARGET/f'审阅/人工复核工作/{cid}_all_frame_video_check.json'
        v = read(vp)
        need(v.get('status') == 'passed_all_frame_video_checks' and v['metadata_sha256'] == meta_sha,
             f'{cid}: 全帧视频检查缺失或过期')
        selection.add(vp)
        for role, key in (('alpha', 'alpha_video'), ('comparison', 'comparison_video')):
            vr = v['videos'][role]
            need(vr['path'] == m[key] and vr['decoded_frame_count'] == 121 and
                 [f['frame'] for f in vr['frames']] == list(range(1, 122)) and
                 vr['max_source_pts_error_sec'] <= .0011, f'{cid}: 视频证明帧或时间不完整')
            selection.add(TARGET/m[key], vr['sha256'])
            for f, mf in zip(vr['frames'], m['frames']):
                if role == 'alpha':
                    need(f['reference_sha256'] == mf['output_rgba_sha256'], f'{cid}: 视频逐帧引用旧PNG')
                    need(f['transparent_exterior_median'] == 0 and f['opaque_interior_median'] >= 250 and
                         f['alpha_silhouette_iou'] >= .99 and f['opaque_rgb_mean_absolute_error'] < 8,
                         f'{cid}: 第 {f["frame"]} 帧透明视频指标未通过')
                else:
                    need(f['rgb_mean_absolute_error'] < 8, f'{cid}: 对照视频逐帧误差未通过')
                # Include comparison JPEG reference frames so proof can be rerun.
                selection.add(TARGET/f['reference_path'], f['reference_sha256'])
        if passed[cid].get('strict_audit_path'):
            sp = TARGET/passed[cid]['strict_audit_path']
            selection.add(sp, passed[cid]['strict_audit_sha256'])
            doc = read(sp)
            sr = next((q for q in doc.get('clips', [doc]) if q.get('id', q.get('clip_id')) == cid), None)
            need(sr and sr['status'] == 'passed' and sr['metadata_sha256'] == meta_sha and
                 sr['manual_review_sha256'] == sha(hp), f'{cid}: 已登记 strict 记录不绑定当前版本')
        clip_data.append({'id': cid, 'name': NAMES[cid], 'times': [f['time_sec'] for f in m['frames']],
                          'alpha': '丽兹素材库/统一校色/v1/'+m['alpha_video'],
                          'comparison': '丽兹素材库/统一校色/v1/'+m['comparison_video'],
                          'source_video': '丽兹素材库/'+sources[cid]['original_path'],
                          'metadata': mp.relative_to(ROOT).as_posix(),
                          'human': hp.relative_to(ROOT).as_posix(),
                          'review': [{'view': p['view'], 'start': p['start_frame'], 'end': p['end_frame'],
                                      'path': '丽兹素材库/统一校色/v1/'+p['path']} for p in r['pages']],
                          'limitations': h.get('known_source_limitations', h.get('source_observations', []))})
        gate.append({'id': cid, 'frame_count': 121, 'metadata_sha256': meta_sha,
                     'manual_review_sha256': sha(hp), 'review_manifest_sha256': sha(rp)})

    # Import only after cheap registration/manual gates; no global report is written.
    for variable in ('OMP_NUM_THREADS', 'OPENBLAS_NUM_THREADS', 'MKL_NUM_THREADS'):
        os.environ.setdefault(variable, '2')
    from audit_colour_library import audit_clip
    import cv2
    cv2.setNumThreads(2)
    strict = []
    for cid in IDS:
        print(f'只读 strict 全像素核验 {cid} / 121 帧…', file=sys.stderr, flush=True)
        result = audit_clip(LIB, cid, require_review=True)
        need(result['status'] == 'passed', f'{cid}: strict 未通过')
        bound = next(g for g in gate if g['id'] == cid)
        need(all(result[k] == bound[k] for k in ('metadata_sha256', 'manual_review_sha256', 'review_manifest_sha256')),
             f'{cid}: 核验期间版本发生变化')
        strict.append(result)
    for name in ('assets.json', 'manifest.json', 'transitions.json'):
        selection.add(LIB/'索引'/name)
    for name in ('样片说明.txt', '优化结论.txt', '局部边界矫正.json', '裙子蒙版配置.json'):
        selection.add(LIB/'校色样片/v4'/name)
    for name in ('requirements-media.txt', 'docs/第04组完成成果交付说明草稿.md'):
        selection.add(ROOT/name)
    tool_dependencies(selection, ('package_group04_completed.py', 'verify_group04_completed.py',
                                  'audit_colour_library.py', 'build_colour_library.py',
                                  'build_colour_review.py', 'check_colour_video_all_frames.py',
                                  'restore_source_frames.py', 'run_colour_task.py'))
    # Final source rehash closes changes during the strict checks or evidence walk.
    for row in selection.files.values():
        need(sha(ROOT/row['path']) == row['sha256'], f'预检期间文件变化: {row["path"]}')
    report = {'version': 1, 'status': 'passed', 'ids': list(IDS), 'frame_count': 605,
              'generated_at': datetime.now(timezone.utc).isoformat(),
              'progress_snapshot_sha256': progress_sha, 'registration_bindings': bindings,
              'manual_bindings': gate, 'clips': strict}
    check_registration(report)
    return selection, clip_data, report


def browser_page(clips, review_waived=False):
    data = json.dumps(clips, ensure_ascii=False).replace('<', '\\u003c')
    return ('''<!doctype html><html lang="zh-CN"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>第04组 · 完成成果</title>
<style>body{font:16px/1.6 system-ui,sans-serif;margin:24px;color:#292337;background:#f8f6fc}a{color:#6045a0}button,select,input{font:inherit}button{cursor:pointer}section{margin:18px 0;padding:18px;background:white;border:1px solid #ddd4ed;border-radius:12px}.pair{display:grid;grid-template-columns:1fr 1fr;gap:14px}.checker{background:conic-gradient(#d5d2dc 25%,#f5f3f8 0 50%,#d5d2dc 0 75%,#f5f3f8 0) 0/20px 20px}img,video{width:100%;display:block}label{display:block}#slider{width:min(750px,100%)}.pages{display:flex;gap:10px;flex-wrap:wrap}.pages a{white-space:nowrap}@media(max-width:800px){.pair{grid-template-columns:1fr}}</style>
<h1>第04组 · 旋转与风裙</h1><p>5 段 / 605 帧。透明 PNG 是逐帧交付；视频用于播放预览。原片的裁切、遮挡、动作和几何限制仍保留。</p>
__STATUS_BANNER__<p><a href="使用说明.md">使用说明</a> · <a href="__CHECK_PATH__">__CHECK_LABEL__</a> · <a href="逐文件SHA256.json">逐文件 SHA</a> · <a href="证据索引.html">人工证据索引</a> · <a href="方法/v4处理方法.md">v4 方法</a></p>
<select id="clip" aria-label="片段"></select><p id="limits"></p>
<section><div class="pair"><div><h2>透明预览</h2><video id="alpha" class="checker" controls loop muted playsinline></video><p id="alphaFrame"></p></div><div><h2>原 / 新对照视频</h2><video id="comparison" controls loop muted playsinline></video><p id="comparisonFrame"></p></div></div></section>
<section><h2>精确逐帧 PNG</h2><p><button id="prev">上一帧</button> <input id="number" type="number" min="1" max="121" step="1" value="1" aria-label="帧号"> <button id="next">下一帧</button> <span id="frameLabel"></span></p><input id="slider" type="range" min="1" max="121" step="1" value="1" aria-label="逐帧滑块"><div class="pair"><div>原透明素材<a id="originalFull" target="_blank" rel="noopener" title="打开原尺寸 PNG"><img id="original" class="checker" alt="原始透明帧"></a></div><div>最终校色<a id="finalFull" target="_blank" rel="noopener" title="打开原尺寸 PNG"><img id="final" class="checker" alt="最终校色透明帧"></a></div></div><p id="frameLinks"></p></section>
<section><h2>逐帧审阅与文件</h2><p id="records"></p><div id="pages" class="pages"></div></section>
<script>const DATA=__DATA__;const $=id=>document.getElementById(id);let current=DATA[0];
function link(label,path){const a=document.createElement('a');a.textContent=label;a.href=path;return a;}
function frameAt(t){let n=0;for(let i=0;i<current.times.length;i++){if(current.times[i]<=t+.0007)n=i;else break;}return n+1;}
function draw(n){n=Number(n);n=Math.max(1,Math.min(121,Number.isFinite(n)?Math.round(n):1));$('number').value=$('slider').value=n;const fn=`frame_${String(n).padStart(6,'0')}.png`;$('original').src=`丽兹素材库/人物透明序列/${current.id}/${fn}`;$('final').src=`丽兹素材库/统一校色/v1/人物透明序列/${current.id}/${fn}`;$('originalFull').href=$('original').getAttribute('src');$('finalFull').href=$('final').getAttribute('src');$('frameLabel').textContent=`${current.id} 第 ${n} / 121 帧 · ${current.times[n-1].toFixed(4)} 秒`;$('frameLinks').replaceChildren();for(const kind of ['裙子蒙版','上衣保护蒙版','非裙保护蒙版','原色保护蒙版','应用蒙版']){$('frameLinks').append(link(kind,`丽兹素材库/统一校色/v1/${kind}/${current.id}/${fn}`),'　');}}
function select(){current=DATA[$('clip').selectedIndex];for(const role of ['alpha','comparison']){$(role).src=current[role];$(role+'Frame').textContent=`${current.id} 第 1 / 121 帧 · 0 秒`;}$('limits').textContent=current.limitations.join(' ');$('records').replaceChildren(link('metadata',current.metadata),'　',...(current.human?[link('既有人工复查',current.human),'　']:['按用户确认完成，免最终全帧复查。　']),link('原始视频',current.source_video),'　',link('材质标注',`丽兹素材库/统一校色/v1/材质标注/${current.id}.json`));$('pages').replaceChildren();for(const p of current.review)$('pages').append(link(`${p.view} ${p.start}–${p.end}`,p.path));draw(1);}
for(const c of DATA){const o=document.createElement('option');o.textContent=c.id+' '+c.name;$('clip').append(o);}$('clip').onchange=select;$('slider').oninput=e=>draw(e.target.value);$('number').onchange=e=>draw(e.target.value);$('prev').onclick=()=>draw(+$('number').value-1);$('next').onclick=()=>draw(+$('number').value+1);
for(const role of ['alpha','comparison']){const v=$(role);function show(t){$(role+'Frame').textContent=`${current.id} 第 ${frameAt(t)} / 121 帧 · ${t.toFixed(4)} 秒`;}v.addEventListener('timeupdate',()=>show(v.currentTime));if(v.requestVideoFrameCallback){const cb=(now,m)=>{show(m.mediaTime);v.requestVideoFrameCallback(cb);};v.requestVideoFrameCallback(cb);}}select();</script></html>'''.replace('__DATA__', data).replace('__STATUS_BANNER__',
    '<section><strong>5 段 / 605 帧均完成。</strong>4 段已人工及 strict 验收；LZ034 按用户确认完成，免最终全帧复查。<br>用户原话：“不用复查了，这一组全帧”；随后：“z034也视为完成”。<br><a href="交付状态.json">交付状态与说明</a>。本包仅做文件齐全和 SHA 核对，不新增全帧人工、全像素或全视频复查。</section>' if review_waived else '')
    .replace('__CHECK_PATH__', '交付/文件与既有记录核对.json' if review_waived else '交付/当前严格核验.json')
    .replace('__CHECK_LABEL__', '文件与既有记录核对' if review_waived else '严格核验')).encode('utf-8')


METHOD = '''# 第04组 v4 方法及本次验收

本目录只交付 LZ023、LZ032、LZ033、LZ034、LZ041，共 605 帧。原交接包在父目录，原字节保留；该成果目录自身可独立浏览、移动与校验。

只修改对应材质的 RGB。每帧 alpha、透明区域 RGB、1792×1216 画布、片段固定变换、动作和原始时间保持不变。共同直立基准高度为840像素，禁止逐帧重新缩放。

原片 Source 实际材质是边界依据。头发根部/中段/发梢、上衣、袖口、手套、人物自己的右棕靴/左藏蓝靴分开处理；脸、眼、真肤色、白领结、金钮及道具独立保护。遮挡与原片裁切不补画。

裙面为白色亮面和淡紫阴影，保留真实褶皱与暗线；去除裙内金色装饰的色度和装饰亮度边缘。内外裙按完整实物交界分区，不追随移动高光分割。袖口侧面、腰尖、露膝及靴口保护优先，裙布补盖不能跨入这些材质。

已确认 v4 的连续亚像素边界、各部位独立锚点、直接双向光流及全分辨率距离场用于避免递归漂移；本组最终配方含逐帧实物分区。SAM 仅产生候选，需在 Source 逐帧检查并修正，不能把蒙版自洽当作实物边界正确。

最终 whole/head/upper/lower 高清原/新对照全部实际审阅，疑点另做原尺寸近景。严格核验检查逐帧 alpha、透明 RGB、保护区、金色残留、时间戳、文件 SHA 与人工审阅绑定。只有人工复核及 strict 同时通过才交付；自动脚本不替代人工查看。

## 包内定位

- 当前配方：`丽兹素材库/统一校色/v1/材质标注/<ID>.json`。
- 冻结算法：每段 metadata 的 `engine_snapshot.files`；按段绑定，不能强行把不同快照统一为一个。
- 四视图与调色锚点：`丽兹素材库/统一校色/v1/参考`。
- 五类逐帧输出蒙版：裙子、上衣保护、非裙保护、原色保护、应用蒙版；细材质轮廓在配方里。
- 人工审阅：`丽兹素材库/统一校色/v1/审阅/人工复核`、`审阅/全帧` 及绑定的 `人工复核工作` 文件。
- 历史 v4 方法原文：`丽兹素材库/校色样片/v4/样片说明.txt`、`优化结论.txt` 和局部边界配置。它们叙述历史3段样片，不代表本组当前数量。

保留人工证据与旧绝对路径的原始字节，以免 SHA 失效。`证据路径映射.json` 和 `证据索引.html` 提供可移植的相对链接。只有实际绑定的证据缓存被纳入，不包含整个 SAM 模型/GPU 环境。

## 已知原片限制

LZ023 开头保持姿势、大旋转裙摆及源光束；LZ032 蓝色帽/线圈是独立道具，指尖和道具形变保留；LZ033 回旋探身并非完整鞠躬；LZ034 32–41 帧抬手/头部原片裁切（36–37 帧尤其明显），保留源特效与已有标记，不能称为完整全身跳跃；LZ041 风裙形变及背景风效按源素材保留。各段人工记录载有更细的实际观察。RGB 校色不承诺修复源线稿、形体或抠像缺陷。
'''


def generated_files(selection, clips, report):
    mapping = sorted({json.dumps(r, ensure_ascii=False, sort_keys=True): r for r in selection.link_map}.values(),
                     key=lambda r: (r['record'], r['package_path']))
    entries = sorted({r['package_path'] for r in mapping})
    evidence_html = ('<!doctype html><html lang="zh-CN"><meta charset="utf-8"><title>第04组证据索引</title>'
                     '<h1>人工审阅证据</h1><p>原记录字节不变；这里的相对链接对应证据中的原 SHA。</p><ul>' +
                     ''.join(f'<li><a href="{html.escape(p, quote=True)}">{html.escape(p)}</a></li>' for p in entries) +
                     '</ul><p><a href="index.html">返回成果入口</a></p></html>')
    usage = '''# 第04组完成成果

双击 `index.html` 浏览五段最终视频、121帧滑块、原/新 PNG、五类蒙版和全帧审阅页。视频下显示片段号、当前帧号与时间；精确选帧以 PNG 查看器为准。界面无需服务端、联网或主项目。

透明 PNG 是精确逐帧交付，透明 WebM 与对照 MP4 为有损播放预览。两视频均全帧解码核验。点击 PNG 可按文件路径在编辑工具中以原尺寸查看。

该新增目录保留了5段原始视频及原归一化透明PNG，因此移动整个新增目录仍能查看原/新对照。父目录是原交接快照，不要覆盖；全库索引保留原字节，含其他编号仅供语义/衔接参考，那些编号的产物没有复制到此处。本入口只展示本组五段。

本包由“5段已登记验收 + 当前人工复查/证据SHA + fresh strict全像素检查 + 605帧视频证明”共同放行。`交付/当前严格核验.json` 为这次只读 strict 结果。旧历史记录仍按原字节保存；查找迁移后的证据用 `证据路径映射.json` 与 `证据索引.html`，不要修改证据JSON中的旧路径或SHA。

校验所有文件（仅需 Python 3.10+ 标准库，不用 GPU）：

```powershell
python -X utf8 tools/verify_group04_completed.py --root .
```

`逐文件SHA256.json` 列出除自身与侧车外的每个文件；`逐文件SHA256.json.sha256` 校验清单本身。此校验检测缺失、变更、额外文件、路径越界和重解析链接。它证明交付字节完整，不代替人工审图。

媒体复核/再开发用 `requirements-media.txt`，包内 `tools` 是必要脚本及其本地导入依赖，冻结算法按每段 metadata 绑定。不要在这份已验收成果中直接重跑导出：先另建工作副本；对运行中脚本的字体、GPU与路径约束按实际环境设置。包内未附 SAM 模型或Python虚拟环境，直接浏览和标准库SHA校验不需要这些依赖。没有定时任务、监控或 GitHub 上传。

完整处理原则与原片限制见 `方法/v4处理方法.md`。请勿把源片已有裁切、遮挡、形变或抠像边缘误当作已修复。
'''
    need(selection.progress_snapshot is not None, '缺少原字节验收登记快照')
    return {'index.html': browser_page(clips), '使用说明.md': usage.encode('utf-8'),
            '丽兹素材库/统一校色/v1/审阅/处理进度.json': selection.progress_snapshot,
            '方法/v4处理方法.md': METHOD.encode('utf-8'),
            '任务范围.json': encoded({'group': '04_旋转与风裙', 'ids': list(IDS), 'frame_count': 605,
                                      'status': 'accepted_delivery', 'no_automatic_upload': True}),
            '交付/当前严格核验.json': encoded(report), '证据路径映射.json': encoded(mapping),
            '证据索引.html': evidence_html.encode('utf-8')}


def write_exclusive(dest, relative, data):
    rel = PurePosixPath(relative)
    need(not rel.is_absolute() and '..' not in rel.parts, f'非法相对路径: {relative}')
    path = inside(dest/Path(*rel.parts), dest)
    path.parent.mkdir(parents=True, exist_ok=True)
    no_reparse(path.parent)
    with path.open('xb') as f:
        f.write(data)
    return {'path': relative, 'bytes': path.stat().st_size, 'sha256': sha(path)}


def execute(dest, selection, generated, report):
    # Verify destination and source snapshot again before the first external write.
    need(destination(dest.name) == dest, '目标路径改变')
    check_registration(report)
    need(not (set(generated) & set(selection.files)), '生成文件与复制文件重名')
    rows = [*selection.files.values()]
    for row in rows:
        p = inside(ROOT/row['path'], ROOT)
        need(p.stat().st_size == row['bytes'] and sha(p) == row['sha256'], f'预检后源文件变化: {p}')
    total = sum(r['bytes'] for r in rows) + sum(map(len, generated.values()))
    need(shutil.disk_usage(dest.parent).free > total + 512*1024*1024, '目标盘剩余空间不足（含512MiB余量）')
    dest.mkdir(exist_ok=False)
    # Failure intentionally leaves a new incomplete directory; no deletion/resume/overwrite.
    for row in sorted(rows, key=lambda r: r['path']):
        src, dst = inside(ROOT/row['path'], ROOT), inside(dest/row['path'], dest)
        dst.parent.mkdir(parents=True, exist_ok=True)
        no_reparse(dst.parent)
        with src.open('rb') as rf, dst.open('xb') as wf:
            shutil.copyfileobj(rf, wf, 1024*1024)
        need(dst.stat().st_size == row['bytes'] and sha(dst) == row['sha256'], f'复制后SHA不匹配: {row["path"]}')
    for relative, data in generated.items():
        rows.append(write_exclusive(dest, relative, data))
    # Reject changed global registration or current manual/metadata after copying.
    check_registration(report)
    for bind in report['manual_bindings']:
        cid = bind['id']; mp = TARGET/'人物透明序列'/cid/'metadata.json'
        need(sha(mp) == bind['metadata_sha256'], f'{cid}: 复制期间metadata变化')
        if bind.get('manual_review_sha256'):
            need(sha(TARGET/read(mp)['manual_review_path']) == bind['manual_review_sha256'], f'{cid}: 复制期间人工记录变化')
        for video in bind.get('videos', {}).values():
            need(sha(ROOT/video['path']) == video['sha256'], f'{cid}: 复制期间视频变化')
    # Only a fully copied, re-hashed payload receives the success manifest.
    for row in rows:
        need(sha(dest/row['path']) == row['sha256'], f'交付末检失败: {row["path"]}')
    manifest = {'version': 1, 'status': 'complete_verified_delivery', 'group': '04_旋转与风裙',
                'ids': list(IDS), 'frame_count': 605, 'generated_at': datetime.now(timezone.utc).isoformat(),
                'hash_exclusions': ['逐文件SHA256.json', '逐文件SHA256.json.sha256'],
                'file_count': len(rows), 'bytes': sum(r['bytes'] for r in rows),
                'files': sorted(rows, key=lambda r: r['path'])}
    if report.get('review_waived_by_user'):
        manifest.update(review_policy='user_confirmed_review_waiver_for_LZ034',
                        completion_basis=report['completion_basis'],
                        accepted_ids=report['accepted_ids'], user_confirmed_ids=['LZ034'])
    write_exclusive(dest, '逐文件SHA256.json', encoded(manifest))
    write_exclusive(dest, '逐文件SHA256.json.sha256', (sha(dest/'逐文件SHA256.json')+'  逐文件SHA256.json\n').encode('utf-8'))
    print(json.dumps({'status': 'copied_and_verified', 'destination': str(dest), 'files': len(rows),
                      'sha256_manifest': sha(dest/'逐文件SHA256.json')}, ensure_ascii=False, indent=2))


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--execute', action='store_true', help='显式执行；默认只读完整预检，不创建目标')
    ap.add_argument('--deliver-without-rereview', action='store_true',
                    help='仅第04组：4段保留既有验收，LZ034按用户确认完成免最终全帧复查；只做文件/SHA核对')
    ap.add_argument('--name', default='完成成果_'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ'),
                    help='尚不存在的直接子目录名；默认含UTC时间戳')
    args = ap.parse_args()
    dest = destination(args.name)
    if args.deliver_without_rereview:
        from package_group04_review_waiver import preflight_waived, generated_waived
        selection, clips, report = preflight_waived()
        generated = generated_waived(selection, clips, report)
    else:
        selection, clips, report = preflight()
        generated = generated_files(selection, clips, report)
    if not args.execute:
        print(json.dumps({'status': 'plan_passed_no_copy', 'destination': str(dest), 'ids': list(IDS),
                          'frames': 605, 'copy_files': len(selection.files), 'generated_files': list(generated),
                          'copy_bytes': sum(r['bytes'] for r in selection.files.values()),
                          'strict_status': report['status'], 'evidence_links': len(selection.link_map)},
                         ensure_ascii=False, indent=2))
        return
    execute(dest, selection, generated, report)


if __name__ == '__main__':
    try:
        main()
    except (ValueError, OSError, KeyError) as exc:
        print(f'交付已停止：{exc}\n未覆盖或删除旧文件；若执行中断，新目录保留为未完成，不能作为交付。', file=sys.stderr)
        raise SystemExit(1)
