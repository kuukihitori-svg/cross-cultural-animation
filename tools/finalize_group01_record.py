"""Write a group01 completion record only after all five current strict bindings pass."""
import json, html
from pathlib import Path
from datetime import datetime, timezone
import sync_group01_delivery as delivery

root=Path(__file__).resolve().parent.parent
results=delivery.validate(root)
target=root/delivery.PART
handoff=target/delivery.HANDOFF
assets={a['id']:a for a in delivery.READ(root/'丽兹素材库/索引/assets.json')['assets']}
now=datetime.now(timezone.utc).isoformat()
rows=[]
for cid in delivery.IDS:
    item=results[cid]
    rows.append({'id':cid,'short_name':assets[cid]['short_name'],
        'frame_count':item['strict']['frame_count'],'status':'accepted_strict_passed',
        'handoff':f'{cid}_完成交接.json','handoff_sha256':item['handoff_sha256'],
        'metadata_sha256':item['strict']['metadata_sha256'],
        'manual_review_sha256':item['strict']['manual_review_sha256'],
        'source_limitations':item['handoff'].get('source_limitations',[]),
        'unresolved_issues':[]})
assert sum(r['frame_count'] for r in rows)==605
state={'status':'group01_completed_strict_verified','generated_at':now,
       'scope':delivery.IDS,'clip_count':5,'frame_count':605,'clips':rows,
       'review_scope':'All frames actually reviewed, source material boundaries checked, both encoded videos decoded and independently audited.',
       'constraints':['Only local RGB corrected; source alpha, canvas, fixed transform, action and timing unchanged.','Other groups not included in this completion claim.','No GitHub upload or recurring task.'],
       'destination':str(delivery.DEFAULT_DEST),'destination_verification_record':'See destination 当前状态.json and 本轮回交记录.json for the separately verified copy.'}
delivery.write(handoff/'完成状态.json',state)
parts=['<!doctype html><html lang="zh-CN"><meta charset="utf-8"><title>第01组完成报告</title>',
 '<style>body{font:17px/1.7 system-ui;max-width:960px;margin:48px auto;padding:0 24px;color:#292333}table{border-collapse:collapse;width:100%}td,th{padding:10px;border-bottom:1px solid #ccc;text-align:left}a{color:#684491}</style>',
 '<h1>第01组：5段、605帧已完成验收</h1>',
 '<p>本组已完成实际逐帧画面复查、源材质边界核对、全部视频帧解码及独立像素核验。裙子使用白底和淡紫阴影，保留褶皱；保护上衣、袖口、皮肤、靴子和道具。原始透明度、画布、位置、动作和时序保持不变。</p>',
 '<p><a href="../../../第01组.html">打开第01组动画与逐帧查看器</a> · <a href="完成状态.json">机器可读验收状态</a></p>',
 '<table><tr><th>片段</th><th>名称</th><th>帧数</th><th>记录</th></tr>']
for r in rows:
    parts.append(f'<tr><td>{r["id"]}</td><td>{html.escape(r["short_name"])}</td><td>{r["frame_count"]}</td><td><a href="{r["handoff"]}">完成交接与文件哈希</a></td></tr>')
parts+=['</table><h2>使用与限制</h2><p>透明 PNG 序列是精确 alpha 交付；WebM 与对照 MP4 用于预览。原片的线稿、动作中衣料几何变化、压缩色光及既有透明边缘问题没有重绘修复，具体见各片验收记录。</p>',
 '<p>LZ027 包含数量和颜色变化的网帽道具，已保留并独立保护；不宜直接作为无道具的空手解说素材。LZ026 背手时手部被遮挡，不适合手指细节展示。</p>',
 '<p>本报告只确认第01组五段，不代表全44段完成。没有阶段上传、后台定时任务或自动同步。D盘回交结果以任务包中的当前状态和文件清单为准。</p>',
 '<p>方法与复查：先按实际 Source 像素确认各材质，再用独立保护边界、局部 RGB 调整和连续裙褶明暗处理；快速手部动作补逐帧边界，生成后查看整体、头部、上部、下部及关键原尺寸近景。保护蒙版自洽不代替实际视觉检查。</p>',
 '<p>验收记录时间：'+html.escape(now)+'</p></html>']
(handoff/'完成报告.html').write_text('\n'.join(parts),encoding='utf8')
(target/'第01组.html').write_text(delivery.browser(results,{cid:assets[cid]['short_name'] for cid in delivery.IDS}),encoding='utf8')
record_path=target/'审阅/交接/第01组续作记录.json'
d=delivery.READ(record_path)
d.update(status='all_five_strict_verified_pending_D_copy',updated_at=now,completed_frames=605,remaining_in_group=[],active_clip=None,
 completed_in_this_session=[{'id':cid,'frame_count':results[cid]['strict']['frame_count'],'handoff_path':str((handoff/f'{cid}_完成交接.json').relative_to(root)),'handoff_sha256':results[cid]['handoff_sha256']} for cid in delivery.IDS])
delivery.write(record_path,d)
print('Wrote group01 completion evidence:5 clips /605 frames. Shared progress and D pack untouched.')
