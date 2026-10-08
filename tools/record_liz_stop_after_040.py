"""Record the user-requested stop only after actual LZ040 acceptance."""
from pathlib import Path
import json, hashlib
from datetime import datetime, timezone

ROOT=Path(__file__).resolve().parent.parent
T=ROOT/'丽兹素材库/统一校色/v1'
read=lambda p:json.loads(p.read_text(encoding='utf8'))
def write(p,d):p.write_text(json.dumps(d,ensure_ascii=False,indent=2)+'\n',encoding='utf8')
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
p=T/'审阅/处理进度.json';d=read(p)
assert (d['passed_clip_count'],d['passed_frame_count'],len(d['pending_clips']),d['pending_frame_count'])==(24,2808,20,2396)
assert 'LZ040' in {r['id'] for r in d['passed_clips']}
for r in d['passed_clips']:
    assert sha(T/f"人物透明序列/{r['id']}/metadata.json")==r['metadata_sha256']
d.update(status='stopped_by_user_after_LZ040',generated_at=datetime.now(timezone.utc).isoformat(),
         latest_handoff_report='审阅/交接/完成040后停工交接报告.md',
         latest_handoff_state='审阅/交接/完成040后任务状态.json',
         stop_instruction='Only finish LZ040, then stop grading; preserve and split remaining work into four D-drive folders.',
         background_processing=False,upload_performed=False)
write(p,d)
plan=read(T/'审阅/交接/四组任务打包计划.json')
state={'status':d['status'],'source_progress_sha256':sha(p),'accepted':d['passed_clips'],
       'pending_clips':d['pending_clips'],'accepted_clip_count':24,'accepted_frame_count':2808,
       'pending_clip_count':20,'pending_frame_count':2396,'groups':[
       {'folder':str(Path('D:/丽兹校色任务')/g['name']),'ids':g['ids'],'frame_count':g['frame_count']}
       for g in plan['groups']],'upload_performed':False,'automatic_processing':False}
write(T/d['latest_handoff_state'],state)
text='''# 完成 LZ040 后停工交接

用户最新要求“完成040后就停止”。LZ040 已完成 121 帧局部校色、四区域全帧实际复查、视频全帧解码核验和独立像素审计；现已停止后续校色。

主项目当前验收 24/44 段、2808/5204 帧。剩余 20 段、2396 帧均未验收，不以导出文件或审阅页存在视为完成。LZ016、LZ020 保留当前工作及未决问题，未继续推进。

## LZ040 交付与复查

- 透明 PNG：`../../人物透明序列/LZ040/`（相对本交接目录）。实际链接和视频路径以该目录 metadata.json 为准。
- 原始 RGBA 的 alpha、每帧位置、画布、动作与时间保持不变；白裙、淡紫阴影及原有褶皱按既定 v4 方法处理。
- Source 材质边界与正式输出分开实际核对；手指、手套、袖口、金属饰件与靴子独立保护，真实指缝裙布按实际边界补齐。
- 44 张四区域全帧审阅页及原/校色手部放大对照见 `../全帧/LZ040/` 和 `../人工复核工作/`；严格审计为 `../人工复核工作/LZ040_strict_pixel_audit.json`。
- 保留源片已有线稿、运动模糊、几何变化和边缘瑕疵；本次不重绘源片。

## 四个独立任务包

每包包含 5 段未完成素材、对应 Source 与 alpha/原始 RGBA、当前候选及问题记录、已确认的三段 v4 参照、冻结引擎、工具、v4 方法及接续说明。每包先读 `任务说明.md`、`当前状态.json`、`全库停工状态.json`，再查看片段工作记录。勿把原素材抠图验收或历史交接数量当作统一校色验收。

'''
for g in state['groups']:
    text+=f"- `{g['folder']}`：{'、'.join(g['ids'])}，{g['frame_count']} 帧。\n"
text+='''
目录交付的最终完整性以 `四组D盘交付核验.json` 的通过状态为准；每包附 `任务包清单.json`，逐文件记录字节数和 SHA256。

本轮未上传 GitHub。没有新增定时同步、监控或后台续做；恢复处理需用户后续指示。历史云端交接文档保留用于追溯，当前数量以本报告及绑定的处理进度为准。
'''
(T/d['latest_handoff_report']).write_text(text,encoding='utf8')
print('Stopped after accepted LZ040: 24 clips/2808 frames; remaining 20/2396.')
