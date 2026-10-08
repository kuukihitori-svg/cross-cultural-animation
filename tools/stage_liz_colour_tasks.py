"""Snapshot four independent, unfinished Liz task folders within the workspace.

Only copies files and writes packaging documentation. Never grades, schedules,
installs, uploads, alters original media, or writes outside the source workspace.
"""
from pathlib import Path
from datetime import datetime, timezone
import argparse, hashlib, json, re, shutil

GROUPS=[('01_回旋与举指',['LZ016','LZ025','LZ026','LZ027','LZ039']),
        ('02_连转与折返',['LZ017','LZ020','LZ028','LZ036','LZ043']),
        ('03_提裙与持帽',['LZ021','LZ024','LZ029','LZ037','LZ044']),
        ('04_旋转与风裙',['LZ023','LZ032','LZ033','LZ034','LZ041'])]
PILOTS=['LZ001','LZ009','LZ014']
CURRENT_NOTES={
 'LZ016':'最新121正式PNG和44审阅页已生成，44页实际审阅为0；18张最新native已实际看。先读agent_boundary_handoff_20261008_LZ016.md与边界组/LZ016_20261008/bundle_manifest.json，完成全部四区域121帧审阅，修正后再视频/strict。不能按生成数量验收。',
 'LZ020':'停止包包含13材质×97Source、11对象×9种子和9inner种子；Source下部17页已实际看，最新9RGB草稿head/lower18native已看，upper9未看。最新README明确问题：12/36内裙边界平切横线，73/84金色裙纹被误作暖肤保护，60真布残余暗点/原alpha洞待辨，36袖口与全部9帧upper未看。靴身份9–18及65–97已按物理腿改，27/40脚尖小岛已修，完整97RGB仍未看。先读LZ020_stop_bundle_20261008/README_继续前必读.md，禁止盲跑旧inner helper覆盖。',
 'LZ025':'只到Source种子：9姿态×9材质81种子。初版18页实际看过但页被随后覆盖，最终页只实看head1/13/16。发现眼睛误属hair、白领结外边漏、深紫肩部漏。未视频跟踪、未导入canonical、未正式导出。先读LZ025_stop_bundle_20261008/README_继续前必读.md。',
 'LZ036':'源裙121旧轮实际看过但未验收，51–60/110袖口/发的小误选、61–75后裙碎点需辨认。独立四对象手部1–31仅旧Root曾看19–24，本组未全看。未开启新校色。',
 'LZ017':'只保留源裙和旧候选；转背/连续三圈各部位需独立语义，发卷浅蓝封闭区原版已记为有限可用，不能随意删成背景。',
 'LZ027':'145帧，1到4顶网帽及人物手部变化需完整protected_other几何；不能给蓝色道具套人物发色，也不能把独立道具删掉。',
 'LZ028':'121帧，57–65帽子被原画上缘裁切/淡出，禁止补画缺失形状；双手和帽子交叉须独立保护。',
 'LZ029':'戴帽摘帽经过脸部，人物/帽子/双手遮挡要分别跟踪，网孔与指尖全部实际原尺寸查。',
 'LZ032':'悬浮蓝色线圈帽为独立道具，和掌心有空隙，必须保留蓝线及独立alpha。',
 'LZ034':'32–41源头顶/举手出画，36–37尤其明显；只校源现有RGB，不以扩画布虚构完整人物。',
 'LZ043':'145帧，单臂横胸后转背/斜侧，靴颜色随视角换屏幕侧；依人物自身左右身份标注，禁止固定screen-left。',
}

def read(p):return json.loads(p.read_text(encoding='utf-8-sig'))
def write(p,value):
    p.parent.mkdir(parents=True,exist_ok=True)
    p.write_text(json.dumps(value,ensure_ascii=False,indent=2)+'\n',encoding='utf8')
def sha(p):
    with p.open('rb') as stream:return hashlib.file_digest(stream,'sha256').hexdigest()

def add_tree(selected,root,base,*,exclude=()):
    if not base.exists():return
    if base.is_file():selected.add(base.relative_to(root));return
    for p in base.rglob('*'):
        if p.is_file() and not any(z in p.relative_to(base).parts for z in exclude):selected.add(p.relative_to(root))

def files_for(root,ids):
    lib=root/'丽兹素材库';target=lib/'统一校色/v1';selected=set()
    for p in (root/'tools').iterdir():
        if p.is_file() and p.suffix in ('.py','.cjs'):selected.add(p.relative_to(root))
    add_tree(selected,root,root/'requirements-media.txt')
    # Preserve complete IDs and endpoint relationships as historical context.
    add_tree(selected,root,lib/'索引')
    add_tree(selected,root,target/'参考')
    add_tree(selected,root,target/'算法快照')
    # v4 is the approved read-only comparison. Its viewer needs v1 and v3 PNGs.
    add_tree(selected,root,lib/'校色样片/v4',exclude=('.cache',))
    for version in ['v1','v3']:
        add_tree(selected,root,lib/f'校色样片/{version}/人物透明序列')
        for name in ['样片索引.json','样片说明.txt','参考']:
            add_tree(selected,root,lib/f'校色样片/{version}'/name)
    for cid in PILOTS:
        add_tree(selected,root,lib/'人物透明序列'/cid)
    for name in ['使用说明.txt','素材命名索引.txt','兼用卡索引.txt']:
        add_tree(selected,root,lib/name)
    # Use verified model/source files, not the 6GB host-specific virtualenv.
    for name in ['provenance.json','gpu_runtime_verified.json','official-source.zip','sam2.1_hiera_tiny.pt']:
        add_tree(selected,root,lib/'.cache/sam2-local'/name)
    for p in (lib/'.cache/sam2-local').glob('*.json'):
        if 'LZ040' not in p.name:add_tree(selected,root,p)
    for p in (lib/'.cache').glob('root7*.py'):add_tree(selected,root,p)
    for p in (lib/'.cache/统一校色').glob('root7*.py'):add_tree(selected,root,p)
    handoff=target/'审阅/交接'
    for p in handoff.iterdir():
        if p.is_file() and p.suffix in ('.md','.json') and p.name not in ['四组任务打包计划.json']:
            add_tree(selected,root,p)
    # Read-only common historic seed bundles. Specific current bundles below.
    add_tree(selected,root,handoff/'palette_resume_bundle_20261007')
    add_tree(selected,root,handoff/'边界组',exclude=('LZ016_20261008',))
    for cid in ids:
        for base in ['原始视频','命名视频']:
            for p in (lib/base).glob(f'{cid}*'):add_tree(selected,root,p)
        for base in ['人物透明序列','道具透明序列','人物预览']:
            add_tree(selected,root,lib/base/cid)
        for base in ['人物透明视频']:
            for p in (lib/base).glob(f'{cid}*'):add_tree(selected,root,p)
        add_tree(selected,root,lib/'.cache/frames'/cid)
        add_tree(selected,root,lib/'.cache/alpha'/cid)
        add_tree(selected,root,target/'材质标注'/f'{cid}.json')
        for base in ['人物透明序列','裙子蒙版','上衣保护蒙版','非裙保护蒙版','原色保护蒙版','应用蒙版','预览']:
            add_tree(selected,root,target/base/cid)
        add_tree(selected,root,target/'审阅/全帧'/cid)
        add_tree(selected,root,target/'审阅/人工复核'/f'{cid}.json')
        for p in (target/'审阅/人工复核工作').glob(f'{cid}*'):add_tree(selected,root,p)
        for p in (target/'视频').glob(f'{cid}*'):add_tree(selected,root,p)
        for base in ['prompts','tracks','config_candidates']:
            add_tree(selected,root,lib/'.cache/sam2-local'/base/cid,exclude=('jpeg_inputs',))
        for base in ['masks']:
            add_tree(selected,root,target/'.cache'/cid/base)
        for base in ['comparison','drafts/人物透明序列','candidate_rgb','completed_clips']:
            add_tree(selected,root,target/'.cache'/base/cid)
        add_tree(selected,root,target/'.cache/completed_clips'/f'{cid}.json')
        # Preserve independent source-only helpers; their names are historical.
        for folder in [lib/'.cache',lib/'.cache/统一校色']:
            for p in folder.iterdir():
                if p.is_file() and p.suffix in ('.py','.json','.txt','.log') and (cid in p.name or p.name.startswith(cid[2:]+'_')):
                    add_tree(selected,root,p)
        for folder in (lib/'.cache/统一校色').glob(cid[2:]+'_*'):
            if folder.is_dir():add_tree(selected,root,folder)
        for folder in (lib/'.cache').glob(cid[2:]+'_*'):
            if folder.is_dir():add_tree(selected,root,folder)
        for folder in [lib/'审阅/原帧'/cid,lib/'审阅/透明全帧'/cid,target/'审阅/工作'/cid]:
            add_tree(selected,root,folder)
        if cid=='LZ016':add_tree(selected,root,handoff/'边界组/LZ016_20261008')
        if cid=='LZ020':add_tree(selected,root,handoff/'LZ020_stop_bundle_20261008')
        if cid in ['LZ025','LZ036']:
            add_tree(selected,root,handoff/'LZ025_stop_bundle_20261008')
            # Older Source whole-skirt/hand bundle may be restored independently.
            add_tree(selected,root,handoff/'catalog_022_025_036_source_candidates_20261007.zip')
    return sorted(selected,key=lambda p:p.as_posix())

def clip_state(root,cid,asset):
    lib=root/'丽兹素材库';target=lib/'统一校色/v1';p=target/'人物透明序列'/cid/'metadata.json'
    m=read(p) if p.exists() else {};config=target/'材质标注'/f'{cid}.json';review=target/'审阅/全帧'/cid/'manifest.json'
    return {'id':cid,'short_name':asset['short_name'],'frame_count':asset['frame_count'],'summary':asset['summary'],
        'appearance_group':asset['appearance_group'],'original_quality_limits':asset.get('quality_notes',[]),
        'status':'pending_not_accepted','canonical_recipe_sha256':sha(config) if config.exists() else None,
        'formal_png_count':len(list((target/'人物透明序列'/cid).glob('frame_*.png'))),
        'formal_metadata_status':m.get('status'),'formal_metadata_sha256':sha(p) if p.exists() else None,
        'formal_metadata_matches_current_recipe':m.get('config_sha256')==sha(config) if p.exists() and config.exists() else None,
        'formal_review_manifest_sha256':sha(review) if review.exists() else None,
        'generated_review_page_count':len(read(review).get('pages',[])) if review.exists() else 0,
        'handoff_note':CURRENT_NOTES.get(cid,'仍为候选/未验收；读保存的Source候选和实看记录，按真实材质独立标注及全帧复查。'),
        'acceptance_warning':'原素材索引中的reviewed/transparent_complete指旧原版抠图审核，不是统一校色验收。当前包内校色文件存在也不表示passed。'}

def instructions(group,states,progress):
    ids=[z['id'] for z in states];n=sum(z['frame_count'] for z in states)
    rows='\n'.join(f"| {z['id']} | {z['short_name']} | {z['frame_count']} | {z['formal_png_count']} | 未验收 |" for z in states)
    notes='\n\n'.join(f"**{z['id']}：** {z['handoff_note']}\n\n原片限制：{'；'.join(z['original_quality_limits']) or '见原片metadata。'}" for z in states)
    return f'''# 丽兹校色任务 {group}：5段 / {n}帧

只接续 {', '.join(ids)}。所有原编号不变，本包全部是未验收任务，不启动任何自动上传或定时任务。用户本轮只授权主项目完成040后停止；资料包供以后明确续做。先读本说明、任务范围.json、当前状态.json，再用 `python tools/verify_colour_task_pack.py`核对文件。包内没有Git仓库、账号凭据、宿主venv或上传脚本。

| 原编号 | 简短名称 | 原片帧数 | 当前统一校色PNG数 | 校色状态 |
| --- | --- | ---: | ---: | --- |
{rows}

## 从哪看

`index.html`是本任务包导航；已确认v4为 `丽兹素材库/校色样片/v4/index.html`。原始四视图及色彩锚点在 `丽兹素材库/统一校色/v1/参考`。完整只读原素材目录索引在 `丽兹素材库/索引/assets.json`、`transitions.json`；它们保留44个全局编号和跨片关系，但本包只含本组5段及3份只读参考的实际素材。

`原始视频` / `命名视频`保留源片；源原RGB帧在 `.cache/frames`，原生Source alpha在 `.cache/alpha`，均按ID复制原字节，不能用缩放最终alpha冒充Sourcealpha。原RGBA输入位于 `丽兹素材库/人物透明序列/<ID>`及其metadata，固定画布1792×1216、共同840px直立基准与片段固定变换。统一校色的现有JSON/PNG/蒙版/审阅候选在 `统一校色/v1`，其中旧输出可能绑定旧配方，必须核对当前状态.json的匹配字段。

## 当前具体接续点

{notes}

## v4方法与已知陷阱

1. 只改对应部位的RGB，alpha、画布、位置、动作、尺寸逐像素保留；不逐帧缩放，不重绘缺失头/手/帽。
2. 裙布改为四视图的白底和淡紫阴影，剥离裙内金色装饰的色调与装饰亮度边，保留真实褶皱线和裙型。发冠/中发/发梢、上衣、双袖口、手套、人物自身右棕靴/左蓝靴要独立可见材质几何。脸/眼/裸肤/白领结/金钮高光/道具用独立原色保护。
3. 必须看原Source像素。整体bbox不能推出头/上衣中心；衣摆V尖、袖口灰侧、指尖中性高光、膝阴影、靴筒和后裙独立勾边。金钮低饱和高光不能只靠HSV自动保护，裙金纹不能识别为肤色。 原片金钮的蓝灰阴影也属于金属；应在真实衣料局部核对，不能用严格暖色阈值漏掉。裸指保护须按真实手指轮廓优先修正误标为裙布的候选，不能先排除所有旧裙布再寻找手指；手侧金纹粘连仍需逐帧分开。
4. 已确认v4采用连续亚像素衣摆、独立袖口支持、直接双向置信光流和全分辨率距离场。非裙保护优先于裙白补盖，不进行递归漂移/关键帧硬重置。全库工具用每片原源材质标注重建相同原则。
5. SAM仅生成Source候选；提示帧模型输出不保证复制人工种子，必须精确回填人工二值/留SHA后实际检查。轮廓点顺序或点数改变时不能以5个锚线性跨30帧，转身/提裙/手显隐需密集真姿态。Source pixel-cell矩形须x±.5/y±.5同region并集，±.45会产生RGB横条。
6. 检查每一帧whole/head/upper/lower高清原新对照、腰尖及双袖口、膝/靴/后裙，并对关键问题看原尺寸。保护蒙版内RGB相等只能证明自洽，不能证明真实上衣/肤色边界全被保护。

## 依赖与单步命令

Windows Python3.12；`python -m venv .venv`，用 `.venv\\Scripts\\python.exe -m pip install -r requirements-media.txt`安装保存的CPU媒体依赖。ffmpeg由imageio-ffmpeg提供；这些冻结脚本使用Windows微软雅黑/宋体等字体路径，Linux迁移需在新的适配脚本解决字体并实际验证，不随意改冻结5引擎。GPU可选，已经保存官方SAM2.1tiny checkpoint、provenance和官方源代码ZIP，不复制本机6GB虚拟环境；详见GPU依赖说明.md。没有GPU也可人工勾源几何。

先完成Source几何与少量RGB草稿，才整段导出；以下均是手动单步，pack不会自动执行：

```powershell
.venv\\Scripts\\python.exe -X utf8 tools/run_colour_task.py draft --ids {ids[0]} --frames 1 31 61 91 121
.venv\\Scripts\\python.exe -X utf8 tools/run_colour_task.py images --ids {ids[0]}
.venv\\Scripts\\python.exe -X utf8 tools/run_colour_task.py review --ids {ids[0]}
# 先真正逐页看完全帧和关键原尺寸，留下metadata/页SHA及未决问题
.venv\\Scripts\\python.exe -X utf8 tools/run_colour_task.py videos --ids {ids[0]}
.venv\\Scripts\\python.exe -X utf8 tools/run_colour_task.py review --ids {ids[0]}
# 核对视频生成前后PNG/蒙版/页字节完全一致，明确重绑定新metadata证据
.venv\\Scripts\\python.exe -X utf8 tools/run_colour_task.py audit --ids {ids[0]}
```

97/145帧片段使用真实末帧，不把121当全部片段固定末帧。若重新生成视频而comparison缓存缺失，先在新helper从当前原PNG/新PNG重建比较缓存并核对，不覆盖已验收参考。

人工passed记录必须有1..N每帧、全部四区页path+SHA、当前metadata和review manifest SHA、真实issues/corrections与空未决问题，再独立strict通过才将本组片段完成。透明PNG是精确alpha交付，WebM是便捷预览；对两个编码视频全帧解码，检查帧数、PTS、透明度和RGB对应当前PNG。各组产物最终回主项目按原ID合并，避免覆盖已验收片段；数量以绑定的最新主项目进度为准，040尚未实际通过前不得算入验收。

## 证据迁移

原JSON/种子/跟踪manifest原字节保留，Windows绝对路径属于历史绑定。复制文件夹后用 `tools/prepare_colour_task_runtime.py --prompt <本包内提示JSON>`创建新runtime prompt及旧/新SHA绑定，不改旧证据。缓存不是Git上传内容，但为本地独立接续已按CID携带必要Source/种子/追踪/NPZ。旧本机helper可能写死旧缓存路径或从旧备份重建配方，先只读，不盲跑覆盖新配方。016/020停止包自带manifest和恢复指引优先。
'''

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--root',type=Path,default=Path(__file__).resolve().parent.parent)
    ap.add_argument('--out',type=Path)
    ap.add_argument('--stage',action='store_true')
    ap.add_argument('--require-040-passed',action='store_true')
    args=ap.parse_args();root=args.root.resolve();out=(args.out or root/'任务拆分暂存/丽兹校色四组_20261008').resolve()
    if not out.is_relative_to(root) or out==root:raise ValueError('Staging target must be a new subdirectory inside this workspace')
    lib=root/'丽兹素材库';progress=read(lib/'统一校色/v1/审阅/处理进度.json')
    assets={x['id']:x for x in read(lib/'索引/assets.json')['assets']}
    ids={cid for _,group in GROUPS for cid in group}
    expected=set(progress['pending_clips'])-{'LZ040'}
    if ids!=expected:raise ValueError(f'Remaining ID set changed: expected {sorted(expected)}, package {sorted(ids)}')
    if args.require_040_passed and 'LZ040' not in {x['id'] for x in progress['passed_clips']}:
        raise ValueError('Root has not frozen LZ040; no final stopped progress claim is possible')
    handoff=lib/'统一校色/v1/审阅/交接';plan={'status':'local_staging_only_not_colour_acceptance',
        'generated_at':datetime.now(timezone.utc).isoformat(),'source_root':str(root),'staging_root':str(out),
        'remaining_clip_count':20,'remaining_frame_count':2396,'source_progress_sha256':sha(lib/'统一校色/v1/审阅/处理进度.json'),
        'source_passed_clip_count':progress['passed_clip_count'],'source_passed_frame_count':progress['passed_frame_count'],
        'LZ040_frozen_in_source':'LZ040' in {x['id'] for x in progress['passed_clips']},'groups':[]}
    for name,group in GROUPS:
        paths=files_for(root,group);states=[clip_state(root,cid,assets[cid]) for cid in group]
        size=sum((root/p).stat().st_size for p in paths)
        row={'name':name,'ids':group,'frame_count':sum(z['frame_count'] for z in states),'source_file_count':len(paths),'source_bytes':size,'staging_path':str(out/name),'states':states}
        plan['groups'].append(row)
        print(name,len(paths),round(size/1024**3,3),'GiB',row['frame_count'],'frames',flush=True)
        if not args.stage:continue
        dest=out/name
        if dest.exists():raise FileExistsError(f'Will not merge/overwrite an existing staging directory: {dest}')
        dest.mkdir(parents=True)
        files=[]
        for index,rel in enumerate(paths,1):
            src=root/rel;q=dest/rel
            if not src.resolve().is_relative_to(root):raise ValueError(f'Unsafe source member: {src}')
            q.parent.mkdir(parents=True,exist_ok=True)
            before=src.stat();shutil.copy2(src,q);digest=sha(q)
            if before.st_mtime_ns!=src.stat().st_mtime_ns or before.st_size!=src.stat().st_size or sha(src)!=digest:
                raise RuntimeError(f'Source changed during snapshot: {rel}')
            files.append({'path':rel.as_posix(),'sha256':digest,'bytes':q.stat().st_size,'source_relative_path':rel.as_posix()})
            if index%1000==0:print(name,index,'/',len(paths),'files copied and hashed',flush=True)
        documents={
          '任务说明.md':instructions(name,states,progress),
          'AGENTS.md':f'''# 本独立资料包范围\n\n仅允许接续 {', '.join(group)}，全部未验收。未经用户新续做指令不自动运行校色；不上传、不定时、不监控。先读任务说明.md、任务范围.json、当前状态.json。3份v4参考只读，冻结五引擎按任务包清单SHA保留。当前用户指令只让主项目完成040后停止，其他任务资料保留待续。源视频和原RGBA禁止覆盖；所有校色写统一校色/v1新产物。保持全局ID与固定片段变换。whole/head/upper/lower全帧实际查看+关键原尺寸+视频+独立strict才算完成，候选不计入验收。\n''',
          'GPU依赖说明.md':'''# 可选GPU环境\n\n不复制宿主Python虚拟环境，包内含官方SAM源ZIP与SAM2.1tiny模型及provenance SHA。先 `python tools/prepare_colour_task_runtime.py --extract-sam-source`校验并解压。再独立创建`.sam2venv`，安装Torch2.7.1+cu128、torchvision0.22.1（官方PyTorch CUDA12.8 index）、Pillow/NumPy、hydra-core1.3.2、iopath0.1.10、tqdm等官方SAM依赖，`SAM2_BUILD_CUDA=0`、`SAM2_BUILD_ALLOW_ERRORS=1`关闭可选扩展编译，然后从已解压SAM目录以 `pip install --no-build-isolation -e <源目录>`安装。以官方setup.py列出的依赖为准。先核对torch.cuda.is_available和实际设备，不声称包复制就保证CUDA可用。\n\n脚本 `tools/propose_sam2_image_seeds.py` / `propose_sam2_tracks.py`只产生候选。所有mask_path历史绝对路径需另建runtime提示；保存旧/新prompt SHA，模型源/模型SHA也需校验。推理后原Source每帧实际看，精确覆盖人工提示帧，再与原RGB实看校正。未安装GPU也可按真实原像素手工建立JSON几何。\n''',
          'index.html':f'''<!doctype html><meta charset="utf-8"><title>丽兹独立校色任务{name}</title><style>body{{font:18px sans-serif;max-width:950px;margin:48px auto;padding:0 24px;line-height:1.65}}a{{color:#7041aa}}li{{margin:12px 0}}</style><h1>第{name.split('_')[0]}组 · 5段 / {row['frame_count']}帧</h1><p>本组 {', '.join(group)} 全部未验收。资料包只保存接续输入与真实中间证据。</p><ul><li><a href="任务说明.md">中文任务说明与待修问题</a></li><li><a href="当前状态.json">当前逐片状态、配方和元数据哈希</a></li><li><a href="丽兹素材库/校色样片/v4/index.html">用户已确认的 v4 三样片逐帧查看器</a></li><li><a href="丽兹素材库/统一校色/v1/参考/原始四视图.png">人物原始四视图</a></li><li><a href="丽兹素材库/索引/assets.json">全局原素材与衔接索引（仅本组素材已携带）</a></li></ul>'''
        }
        for filename,content in documents.items():(dest/filename).write_text(content,encoding='utf8')
        write(dest/'任务范围.json',{'group':name,'ids':group,'frame_count':row['frame_count'],'all_pending':True,'reference_only_ids':PILOTS,'automatic_upload':False,'scheduled_jobs':False,'source_root_progress_binding':plan['source_progress_sha256']})
        write(dest/'当前状态.json',{'status':'candidate_snapshot_not_delivery','clips':states,'source_progress_snapshot':progress})
        for filename in [*documents,'任务范围.json','当前状态.json']:
            q=dest/filename;files.append({'path':filename,'sha256':sha(q),'bytes':q.stat().st_size,'generated_pack_document':True})
        manifest={'version':1,'status':'copied_hash_verified_not_colour_accepted','ids':group,'frame_count':row['frame_count'],'created_at':datetime.now(timezone.utc).isoformat(),'file_count':len(files),'total_bytes':sum(z['bytes'] for z in files),'files':files}
        write(dest/'任务包清单.json',manifest)
        row.update(package_manifest_sha256=sha(dest/'任务包清单.json'),package_file_count=len(files),package_bytes=manifest['total_bytes'])
        print(name,'snapshot complete',row['package_manifest_sha256'],flush=True)
    write(handoff/'四组任务打包计划.json',plan)
    (handoff/'四组任务打包说明.md').write_text('''# 四组独立任务资料包\n\n仅文件复制和交接，不继续025/036或其他未验收校色，不上传。原ID保持不变，4组各5段共2396帧。\n\n'''+ '\n'.join(f"- {r['name']}：{', '.join(r['ids'])}，{r['frame_count']}帧，{r['source_bytes']/1024**3:.3f}GiB源文件；暂存 `{r['staging_path']}`。" for r in plan['groups']) + '\n\n用 `python tools/stage_liz_colour_tasks.py`只盘点清单，带`--stage`执行workspace内新目录复制；禁止覆盖既有staging。主代理040冻结后重新核对总进度，并在用户指定的D盘目标由主代理复制四目录。每包自带任务说明.md、任务范围.json、当前状态.json、文件SHA清单和只读核验工具。原素材完整索引的reviewed是旧抠图审核，所有本包统一校色片段仍未验收。\n',encoding='utf8')
    print('Plan saved:',handoff/'四组任务打包计划.json',flush=True)

if __name__=='__main__':main()
