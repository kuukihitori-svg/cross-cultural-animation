"""Explicit group04 delivery after the user's final-review waiver.

File/SHA checks only. This module never performs image, video, or visual audits.
It does not change acceptance registration or any media file.
"""
from datetime import datetime, timezone
import hashlib
import html
import json
from pathlib import Path

import package_group04_completed as p

ACCEPTED = ('LZ023', 'LZ032', 'LZ033', 'LZ041')
WAIVED = 'LZ034'
WAIVER_QUOTE = '不用复查了，这一组全帧'
COMPLETION_QUOTE = 'z034也视为完成'
STATE_PATH = p.TARGET/'审阅/交接/第04组续做/续做状态.json'
WAIVED_METADATA_SHA = '554822d6400ce701df4fb5f3d078f1271b8a96f74a769e5fddfd996ac008333a'
WAIVED_DELIVERY_SHA = 'e4fec14c6214995f314e04320f2a6dfa550d355128d27366a4faea003ea7834d'


def preflight_waived():
    progress_raw = (p.TARGET/'审阅/处理进度.json').read_bytes()
    progress = json.loads(progress_raw.decode('utf-8-sig'))
    passed = {r['id']: r for r in progress['passed_clips']}
    p.need(WAIVED not in passed, '此模式只适用于LZ034按用户确认完成、未登记strict passed的状态')
    bindings = p.registration_bindings(progress, ACCEPTED)
    state_raw = STATE_PATH.read_bytes()
    state = json.loads(state_raw.decode('utf-8-sig'))
    p.need(set(state.get('completed_ids', [])) == set(p.IDS), '第04组自有状态尚未记录五段均完成')
    p.need(set(state.get('accepted_by_this_run', [])) == set(ACCEPTED), '既有四段验收状态不符')
    state_text = json.dumps(state, ensure_ascii=False)
    p.need(WAIVER_QUOTE in state_text and COMPLETION_QUOTE in state_text, '自有状态缺少本轮免复查和确认完成的原话')
    p.need(state['clips'][WAIVED]['status'].startswith('completed_by_user_confirmation'),
           'LZ034自有状态尚未按用户确认完成')
    s = p.Selection()
    s.progress_snapshot = progress_raw
    state_sha = hashlib.sha256(state_raw).hexdigest()
    s.add(STATE_PATH, state_sha)
    sources = {r['id']: r for r in p.read(p.LIB/'索引/manifest.json')['clips']}
    clips, outputs, records = [], [], []
    frames = list(range(1, 122))
    expected_names = {f'frame_{n:06}.png' for n in frames}
    for cid in p.IDS:
        mp = p.TARGET/'人物透明序列'/cid/'metadata.json'
        m, meta_sha = p.read(mp), p.sha(mp)
        p.need(m['clip_id'] == cid and m['frame_count'] == m['source_frame_count'] == 121,
               f'{cid}: metadata范围/帧数不完整')
        p.need([f['frame'] for f in m['frames']] == frames, f'{cid}: metadata未完整绑定121帧')
        human = None
        review_rows = []
        output = {'id': cid, 'frame_count': 121, 'metadata_sha256': meta_sha}
        evidence = []
        frozen_videos = {}
        if cid in ACCEPTED:
            reg = passed[cid]
            p.need(reg['metadata_sha256'] == meta_sha and reg['frame_count'] == 121, f'{cid}: 既有验收metadata绑定变化')
            hp, h, rp, r = p.human_gate(cid, m, meta_sha)
            p.need(reg.get('manual_review_sha256') == p.sha(hp), f'{cid}: 既有人工记录SHA不符')
            sp = p.TARGET/reg['strict_audit_path']
            s.add(sp, reg['strict_audit_sha256'])
            strict = p.read(sp)
            row = next((a for a in strict.get('clips', [strict]) if a.get('id', a.get('clip_id')) == cid), None)
            p.need(row and row['status'] == 'passed' and row['metadata_sha256'] == meta_sha and
                   row['manual_review_sha256'] == p.sha(hp) and row['review_manifest_sha256'] == p.sha(rp),
                   f'{cid}: 既有strict记录不绑定当前文件')
            s.add(hp, reg['manual_review_sha256']); s.add(rp)
            human = hp.relative_to(p.ROOT).as_posix()
            review_rows = r['pages']
            output.update(manual_review_sha256=p.sha(hp), review_manifest_sha256=p.sha(rp))
            evidence.extend([hp, sp, rp])
            if reg.get('independent_review_path'):
                ip = s.add(p.TARGET/reg['independent_review_path'], reg['independent_review_sha256'])
                independent = p.read(ip)
                p.need(str(independent.get('status', '')).startswith('passed') and
                       independent.get('metadata_sha256') == meta_sha and not independent.get('unresolved_issues'),
                       f'{cid}: 独立最终记录不符')
                evidence.append(ip)
            limitations = h.get('known_source_limitations', h.get('source_observations', []))
        else:
            p.need(m.get('status') == 'completed_by_user_confirmation' and
                   m.get('review_status') == 'waived_by_user' and m.get('export_status') == 'complete',
                   'LZ034最终metadata尚未冻结为用户确认完成/免复查/导出完整')
            # If the group record binds metadata, it must bind the frozen revision.
            bound_meta = state['clips'][cid].get('metadata_sha256')
            p.need(bound_meta is None or bound_meta == meta_sha, 'LZ034自有状态引用旧metadata')
            dp = s.add(p.TARGET/'审阅/人工复核工作/LZ034_user_confirmed_delivery.json', WAIVED_DELIVERY_SHA)
            delivery = p.read(dp)
            p.need(delivery.get('clip_id') == cid and
                   delivery.get('metadata_sha256') == meta_sha == WAIVED_METADATA_SHA and
                   delivery.get('status') == 'completed_by_user_confirmation' and
                   delivery.get('review_status') == 'waived_by_user' and delivery.get('export_status') == 'complete',
                   'LZ034用户确认记录没有绑定最终完成版本')
            confirmation = delivery.get('user_confirmation', {})
            p.need(confirmation.get('text') == COMPLETION_QUOTE and
                   confirmation.get('review_waiver_text') == WAIVER_QUOTE,
                   'LZ034用户确认记录缺少本轮原话')
            frozen_videos = {v['kind']: v for v in delivery['videos']}
            p.need(set(frozen_videos) == {'alpha_video', 'comparison_video'} and
                   len(delivery['videos']) == 2, 'LZ034用户确认记录缺少两视频绑定')
            evidence.append(dp)
            rp = p.TARGET/'审阅/全帧'/cid/'manifest.json'
            if rp.is_file():
                r = p.read(rp)
                # Generated sheets are optional. Never include a stale page set.
                if r.get('sample_metadata_sha256') == meta_sha:
                    s.add(rp); review_rows = r.get('pages', []); evidence.append(rp)
            limitations = ['按用户原话“z034也视为完成”确认完成；本轮免最终全帧复查。',
                           '正式审阅页如有附带，仅代表已生成，未作最终人工复查。',
                           '原片32–41帧的抬手/头部裁切及源特效保留。']
        s.add(mp, meta_sha)
        s.add(p.LIB/'人物透明序列'/cid/'metadata.json', m['source_metadata_sha256'])
        s.add(p.LIB/sources[cid]['original_path'], m['source_video_sha256'])
        s.add(p.TARGET/m['config_path'], m['config_sha256'])
        s.add(p.TARGET/'参考/原始四视图.png', m['reference_sha256'])
        s.add(p.TARGET/'参考/色彩锚点.json', m['palette_sha256'])
        for engine in m['engine_snapshot']['files']:
            s.add(p.TARGET/engine['path'], engine['sha256'])
        for directory in [p.TARGET/'人物透明序列'/cid, p.LIB/'人物透明序列'/cid,
                          *(p.TARGET/mask/cid for mask in p.MASKS)]:
            p.need({q.name for q in directory.glob('frame_*.png')} == expected_names, f'{cid}: 文件序列不是完整121帧: {directory}')
        for f in m['frames']:
            name = f'frame_{f["frame"]:06}.png'
            s.add(p.TARGET/'人物透明序列'/cid/name, f['output_rgba_sha256'])
            s.add(p.LIB/'人物透明序列'/cid/name, f['source_rgba_sha256'])
            p.need(set(f['masks_sha256']) == set(p.MASKS), f'{cid}: 五类蒙版SHA不完整')
            for mask, expected in f['masks_sha256'].items():
                s.add(p.TARGET/mask/cid/name, expected)
        videos = {}
        for key in ('alpha_video', 'comparison_video'):
            expected = m.get(key+'_sha256')
            if cid == WAIVED:
                frozen = frozen_videos[key]
                p.need(frozen['path'] == m[key] and (expected is None or expected == frozen['sha256']),
                       'LZ034视频路径或metadata SHA与用户确认记录不同')
                expected = frozen['sha256']
            vp = s.add(p.TARGET/m[key], expected)
            p.need(vp.stat().st_size > 0, f'{cid}: 视频为空')
            if cid == WAIVED:
                p.need(vp.stat().st_size == frozen_videos[key]['bytes'], 'LZ034视频大小与冻结记录不同')
            videos[key] = {'path': vp.relative_to(p.ROOT).as_posix(), 'sha256': p.sha(vp)}
        for row in review_rows:
            s.add(p.TARGET/row['path'], row['sha256'])
        output['videos'] = videos; outputs.append(output)
        records.append({'id': cid, 'completion_basis': 'existing_actual_review_and_strict' if cid in ACCEPTED else 'user_confirmation_review_waived',
                        'status': 'accepted' if cid in ACCEPTED else 'completed_by_user_confirmation',
                        'metadata_sha256': meta_sha,
                        'included_current_evidence': [q.relative_to(p.ROOT).as_posix() for q in evidence]})
        clips.append({'id': cid, 'name': p.NAMES[cid], 'times': [f['time_sec'] for f in m['frames']],
                      'alpha': videos['alpha_video']['path'], 'comparison': videos['comparison_video']['path'],
                      'source_video': '丽兹素材库/'+sources[cid]['original_path'],
                      'metadata': mp.relative_to(p.ROOT).as_posix(), 'human': human,
                      'review': [{'view': ('未终检 · ' if cid == WAIVED else '')+q['view'], 'start': q['start_frame'],
                                  'end': q['end_frame'], 'path': '丽兹素材库/统一校色/v1/'+q['path']} for q in review_rows],
                      'limitations': limitations})
    for name in ('assets.json', 'manifest.json', 'transitions.json'):
        s.add(p.LIB/'索引'/name)
    for name in ('样片说明.txt', '优化结论.txt', '局部边界矫正.json', '裙子蒙版配置.json'):
        s.add(p.LIB/'校色样片/v4'/name)
    s.add(p.ROOT/'requirements-media.txt')
    s.add(p.ROOT/'docs/第04组完成成果交付说明草稿.md')
    p.tool_dependencies(s, ('package_group04_completed.py', 'package_group04_review_waiver.py',
                           'verify_group04_completed.py', 'build_colour_library.py', 'restore_source_frames.py'))
    report = {'version': 1, 'status': 'completed_with_user_confirmed_review_waiver',
              'ids': list(p.IDS), 'frame_count': 605, 'completed_ids': list(p.IDS),
              'accepted_ids': list(ACCEPTED), 'accepted_frames': 484, 'user_confirmed_ids': [WAIVED],
              'review_waived_by_user': True, 'review_waiver_quote': WAIVER_QUOTE,
              'completion_confirmation_quote': COMPLETION_QUOTE,
              'fresh_visual_pixel_video_audits_performed': False,
              'historical_evidence_fully_migrated': False,
              'group_state_snapshot_path': STATE_PATH.relative_to(p.ROOT).as_posix(),
              'group_state_snapshot_sha256': state_sha,
              'progress_snapshot_sha256': hashlib.sha256(progress_raw).hexdigest(),
              'registration_ids': list(ACCEPTED), 'registration_bindings': bindings,
              'manual_bindings': outputs, 'completion_basis': records,
              'generated_at': datetime.now(timezone.utc).isoformat()}
    p.check_registration(report)
    return s, clips, report


def generated_waived(s, clips, report):
    summary = '第04组5段605帧均完成；LZ023、LZ032、LZ033、LZ041已人工与strict验收，LZ034按用户确认完成，免最终全帧复查。'
    status = {k: report[k] for k in ('status', 'completed_ids', 'frame_count', 'accepted_ids', 'accepted_frames',
                                   'user_confirmed_ids', 'completion_basis', 'review_waiver_quote', 'completion_confirmation_quote')}
    status.update(summary=summary, statement='“无需复查”依据本轮用户原话“不用复查了，这一组全帧”；随后用户明确“z034也视为完成”。',
                  historical_evidence_fully_migrated=False,
                  historical_evidence_location=str(p.TARGET/'审阅'),
                  note='既有历史完整记录仍保留主项目；本增量包不声称所有证据引用均已迁移。')
    usage = f'''# 第04组完成成果

**{summary}**

“无需复查”的出处是本轮用户原话：“{WAIVER_QUOTE}”；随后：“{COMPLETION_QUOTE}”。LZ034记为 `completed_by_user_confirmation`，不加入strict的passed登记。本包只核对文件齐全、文件SHA和四段已有验收绑定，没有新增全帧人工、全像素或全视频复查。

双击 `index.html` 即可在本地查看五段视频及逐帧PNG，所有媒体链接均为相对路径，无需网络或服务器。透明PNG是逐帧素材；WebM和对照MP4是播放预览。视频下方显示当前帧号与时间；精确选帧用PNG数字框或滑块，点击图片打开原尺寸文件。五类蒙版均可按帧调用。

本包包含5段原视频、原/新透明PNG各605张、五类蒙版、材质配方、metadata、参考和v4方法。如附带LZ034正式审阅页，仅表示已生成，未做最终人工复查。四段已有人工/strict及独立记录按原字节保存；历史完整证据仍在主项目 `{p.TARGET/'审阅'}`，部分旧路径引用未全部迁移。视频、PNG、蒙版与方法可以独立使用，证据链不能据本包宣称已全部离线迁移。

`交付状态.json` 区分完成依据，`交付/文件与既有记录核对.json` 保存本次文件核对结果，`丽兹素材库/统一校色/v1/审阅/交接/第04组续做/续做状态.json` 是主项目当前状态的原字节快照。父目录原交接快照保持不变。

完整性校验只需Python标准库：

```powershell
python -X utf8 tools/verify_group04_completed.py --root .
```

校验通过仅表示交付文件与逐文件SHA清单一致，不代表对LZ034补做了人工或像素验收。没有定时任务，也没有GitHub上传。再次开发请建立工作副本，保留这份交付。
'''
    method = f'''# 第04组 v4 方法

**{summary}**

只改局部RGB，原始视频与原归一化RGBA保留。人物使用共同画布、840像素直立基准、整段固定变换；不逐帧追平高度，不补画原片缺失部分。源片已存在的裁切、动作形变和抠像边缘仍保留。

以Source实际材质分开头发、上衣、袖口、手套、人物自己的右棕靴/左藏蓝靴；保护肤色、白领结、金钮等。裙布调成白色和淡紫阴影，保留真实褶皱暗线，去掉金色装饰色及装饰亮度边缘。连续亚像素边界、独立锚点、直接双向光流及全分辨率距离场用于减少递归漂移，非裙保护优先于补盖。

内外裙沿实物边界分区，衣摆V口沿深紫衣布真实外缘，不能把深裙褶当作上衣。SAM只提供候选。具体逐帧分区在材质标注JSON中，五类输出蒙版在各自目录；冻结算法按各段metadata的engine_snapshot定位。参考四视图与色彩锚点位于参考目录。

用户本轮取消剩余最终全帧复查并确认LZ034完成，故此段不新增人工/全像素/全视频审查，也不记strict passed。历史v4说明和旧审阅记录保留原文，描述其各自当时的流程，不覆盖本轮授权。

LZ034的32–41帧抬手/头部原片裁切，尤其36–37帧，仍需在使用时考虑。其他片段的源形变、光束/风效等限制见metadata与既有记录。源文件、最终素材和方法可独立使用；历史审阅引用没有全部迁移，详见使用说明。
'''
    evidence = sorted({path for row in report['completion_basis'] for path in row['included_current_evidence']})
    index = '<!doctype html><meta charset="utf-8"><h1>当前记录</h1><p>'+html.escape(summary)+' 历史完整证据保留主项目，旧引用未全部迁移。</p><ul>'+''.join(
        f'<li><a href="{html.escape(q, quote=True)}">{html.escape(q)}</a></li>' for q in evidence)+'</ul><a href="index.html">返回成果入口</a>'
    return {'index.html': p.browser_page(clips, review_waived=True), '使用说明.md': usage.encode('utf-8'),
            '方法/v4处理方法.md': method.encode('utf-8'), '交付状态.json': p.encoded(status),
            '任务范围.json': p.encoded({'group': '04_旋转与风裙', 'ids': list(p.IDS), 'frame_count': 605,
                                      'status': 'completed_with_user_confirmed_review_waiver', 'summary': summary,
                                      'completion_basis': report['completion_basis'], 'no_automatic_upload': True}),
            '丽兹素材库/统一校色/v1/审阅/处理进度.json': s.progress_snapshot,
            '交付/文件与既有记录核对.json': p.encoded(report), '证据索引.html': index.encode('utf-8')}
