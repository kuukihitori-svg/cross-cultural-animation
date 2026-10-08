"""Publish only frozen, reviewed clips in the partial cloud handoff browser."""
from pathlib import Path
import argparse
import json
from datetime import datetime, timezone
from build_colour_library import read, write, sha
from render_colour_library import HTML


def render(library):
    target = library / '统一校色/v1'
    progress = read(target / '审阅/处理进度.json')
    handoff_report = progress.get('latest_handoff_report', '审阅/交接/云端开发交接报告.md')
    handoff_state = progress.get('latest_handoff_state', '审阅/交接/全部片段状态.json')
    catalog = read(library / '索引/assets.json')
    passed = {c['id'] for c in progress['passed_clips']}
    clips = []
    for asset in catalog['assets']:
        cid = asset['id']
        if cid not in passed:
            continue
        mp = target / f'人物透明序列/{cid}/metadata.json'
        m = read(mp)
        human_path = target / m['manual_review_path']
        human = read(human_path)
        review_path = target / f'审阅/全帧/{cid}/manifest.json'
        review = read(review_path)
        if (human['status'] != 'passed' or human['metadata_sha256'] != sha(mp)
                or human['review_manifest_sha256'] != sha(review_path)
                or human.get('unresolved_issues') or m['frame_count'] != asset['frame_count']):
            raise ValueError(f'{cid}: stale or incomplete reviewed release')
        clips.append(dict(id=cid, short_name=asset['short_name'], summary=asset['summary'],
            reusable_tags=asset['reusable_tags'], notes=asset['quality_notes'],
            frame_count=m['frame_count'], duration_sec=asset['duration_sec'],
            frames=[dict(frame=r['frame'], time_sec=r['time_sec']) for r in m['frames']],
            crop=m['fixed_crop_bbox'], original_directory=f'../../人物透明序列/{cid}',
            rgba_directory=f'人物透明序列/{cid}', metadata=mp.relative_to(target).as_posix(),
            metadata_sha256=sha(mp), alpha_video=m['alpha_video'], comparison_video=m['comparison_video'],
            skirt_mask_directory=f'裙子蒙版/{cid}', manual_review=m['manual_review_path'],
            generation=m['generation'], review_pages=review['pages'], release_status='reviewed_and_frozen'))
    data = dict(schema_version=1, status='handoff_partial', generated_at=datetime.now(timezone.utc).isoformat(),
        clip_count=len(clips), frame_count=sum(c['frame_count'] for c in clips),
        expected_clip_count=catalog['clip_count'], expected_frame_count=catalog['source_frame_count'],
        reference='参考/原始四视图.png', source_catalog_sha256=sha(library/'索引/assets.json'), clips=clips,
        pending_clips=progress['pending_clips'],
        handoff_report=handoff_report,
        note='This browser exposes reviewed, frozen exports only; pending exports are working candidates.')
    write(target / '校色索引.json', data)
    html = HTML
    start = "el('status').textContent="
    i = html.index(start)
    j = html.index(';\n', i)
    html = html[:i] + "el('status').textContent=`全帧复查已验收 ${data.clip_count}/${data.expected_clip_count} 段 · ${data.frame_count}/${data.expected_frame_count} 帧。当前页面只展示已完成全帧复查的结果；其他完成依据见处理进度记录。`" + html[j:]
    html = html.replace(' · <a href="校色索引.json">校色索引</a>',
        f' · <a href="校色索引.json">校色索引</a> · <a href="审阅/处理进度.json">当前处理进度</a> · <a href="{handoff_report}">历史交接报告</a> · <a href="{handoff_state}">交接时状态</a>')
    if progress.get('group01_completion_report'):
        html = html.replace(' · <a href="校色索引.json">校色索引</a>',
            f' · <a href="校色索引.json">校色索引</a> · <a href="{progress["group01_completion_report"]}">第01组完成报告</a>')
    html = html.replace('__DATA__', json.dumps(data, ensure_ascii=False).replace('</', '<\\/'))
    (target / 'index.html').write_text(html, encoding='utf-8')
    print(data['status'], data['clip_count'], data['frame_count'], flush=True)


if __name__ == '__main__':
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--library', type=Path, default=Path('丽兹素材库'))
    render(ap.parse_args().library.resolve())
