# 边界组交接：2026-10-07

用户要求现在停止本地新增处理、上传现有成果后转云端继续。本组没有运行中的 GPU、CPU 导出、渲染或审阅 session；没有需终止的进程。以下交接完成后全部文件冻结；不自行 Git。

本组负责 LZ015、016、017、021、023、027、028、029、032、033、034、037、039、041，共 **14 段 / 1718 帧**。只有 **LZ015 / 121 帧**已由本组实际全帧审阅并由 root strict 核验通过。其他 **13 段 / 1597 帧**均为候选或待处理，不能作为已完成校色调用。

## 已通过且冻结的 LZ015

- 完整 121 张透明 PNG、透明视频、对照视频；原 alpha 与透明区域 RGB 逐帧相同，固定画布和固定变换不变。
- 实际看完 whole/head/upper/lower 共 44 页、全部 121 帧；另实际看 21 张旧正式 native 对照和修正候选 native、原源 10×/20× 像素格。
- 真源检查确认 #76、82、83 的 SAM 封闭孔其实是冷蓝/灰后裙。只删除这三个假白裙保护孔；#49/50 真肤色岛保留。#78/79 与 #85 怀疑由原/新/alpha 放大核对排除，未随意修色。
- 修正后实际看全部 3 个改变页（whole/head/lower 第 7 页）；另外 41 页与第一轮实际审阅字节相同。视频收尾后 44 页仍全部字节相同，记录明确复用实际审阅证据。
- 人工复核：`审阅/人工复核/LZ015.json`，SHA256 `978e25b021ba43a369f930f62975b239d7fd637f8e97fcb2c39e8b916dc36a96`。
- 最终 metadata SHA256 `808dd6f6a01290fb06d75b02c67bf66f443c2fc6d28f60756ac023f17557126c`。
- 全帧审阅 manifest SHA256 `7c2c10f94bcf80e5037bd596c40e40879178b2f0e08d0e0d845fb11f2cb73880`。
- 配方 SHA256 `229e697c9350a020d780031832e39fe2a4567037e42eaade230fb1c427e75cf6`。配方约 59 MB 已在正式目录，本交接不重复复制。metadata 的导出阶段标签由独立人工记录及 root strict 验收解释；不要仅为改标签随意重写而破坏绑定。

## 其余逐段真实状态

| 片段 | 帧数 | 实际已看 | 当前未完成及主要问题 |
|---|---:|---|---|
| LZ016 | 121 | 全 121 源裙候选 / 21 页；首裙 native。6 个独立上部原源姿态 1/31/61/75背/91/121；原 48 静图、纠点后 6 Hair、5 Bow 静图全部实际看；12 CF 原源 5px 格实际描绘；最新人工候选只看了 CF12、Hair6、Coat6。 | 最新人工源候选 53 个，**Glove12/Face6/Fingers6/Bow5 的新版本未看**。已看部分仍失败：Hair 混入领缘/部分 coat，粉亮发卷漏；Coat31/61/75/91 存孔及漏肩；CF91右侧左上端有越界小三角。不能立即传播整包。源裙 #50 指尖误选、94/95 指尖疑似越界，尚须真手/裙互斥。 |
| LZ017 | 121 | 全 121 源裙候选 / 21 页、首裙 native。 | #16 头部小 Hair 假岛，#22 指尖误选裙，#86 腿/裙边锯齿；尚无本片独立完整上部多角色种子和 RGB 全片验收。 |
| LZ021 | 121 | 5 姿态原源；首源 whole/waist/持裙灰布上缘 5px 格及最新首裙叠层实际看。 | 持裙手与灰后裙分界需独立多角色跟踪；未跑全裙 GPU、未看正式全帧 RGB。 |
| LZ023 | 121 | 首裙 native；**全 121 Source 裙 21 页全部实际看**，记录 `审阅/人工复核工作/LZ023_sam_whole_skirt_source_review.json`。 | 1–34保持姿态，35后转圈，111后垂手。源裙总体跟随且排除腿/手；81–84 膝边与细后裙仍需 native RGB。其他材质尚无新独立完整跟踪；未正式交付/验收。 |
| LZ027 | **145** | 5 姿态、首源 whole/waist、蓝后裙及白楔 5px 格；最新首裙叠层实际看。 | 真蓝后裙和 alpha很低的白楔已补进首种子；未全145传播。不可用121硬编码。膝/靴与金裙纹不能靠暖色全局分类。 |
| LZ028 | 121 | 5 姿态、首源 whole/waist、蓝后裙格；上一版首裙叠层实看发现12肤色误选。 | 最新仅在两条真腿局部 corridor 删除那12暖肤像素，**该最新叠层尚未看**。未传播/正式 RGB。 |
| LZ029 | 121 | 5 姿态、首源 whole/waist 与首裙叠层实际看。 | 121 单裙 GPU 候选及21审阅页已生成，**全片21源页一页未看**；上部/膝/靴需独立真边界。 |
| LZ032 | 121 | 5 姿态、首源 whole/waist 与最新首裙叠层实际看。 | 左下及两腿间蓝后裙有漏选，需先修种子；N91 靴高光旧肤色候选截止520，应按实际缝线约506重查。无全片新 RGB。 |
| LZ033 | 121 | 5 姿态、首源 whole/waist 与最新首裙叠层、下摆金布/肤色5px格实际看。 | 下摆暖金布是真布不能当皮肤；细肤色 AA 仍需native；N61旧腿截止490/492而真实边缘约504，尚未修。 |
| LZ034 | 121 | 5 姿态、首源 whole/waist，真实 coat末端和双膝5px格。 | 首源 coat端点旧y263落在 coat，新真实端点y272并补膝保护；**这次最新首裙叠层尚未看**。32–41源头/手裁切保持，不补画。无全片传播/验收。 |
| LZ037 | 121 | 5姿态、首裙native；旧 dense lower 全121/11页实际看。 | dense lower 的 Navy上端误接蓝后裙仍未修。新121单裙GPU+21页已生成，**新21页全部未看**；上部独立角色尚待。 |
| LZ039 | 121 | 5姿态、首源 whole/waist 和首裙native。 | 新121单裙GPU+21页已生成，**新21页全部未看**。N61旧腿底486应真边约492；裙金纹暖色假皮肤必须剔除。 |
| LZ041 | 121 | 5姿态、首源 whole/waist 和首裙native。 | 新121单裙GPU+21页已生成，**新21页全部未看**。翻起蓝裙和冷蓝后摆都是裙布，须白/淡紫；不能按蓝靴或裸腿保护。 |

这些片段的旧5锚/dense候选配置中仍有错误；保存它们只为交接，不能把 `材质标注` 文件存在当作验收。

## 非 cache 恢复包

`审阅/交接/边界组/bundle_manifest.json` SHA256：
`2de59685ac2b558c302a16eed482df91f7d83a35f9109e4e7f7e1ab21e886845`

共 235 个复制文件约 3.53 MB：13 个待处理配方快照、21 个 source seed包、原始提示清单及改成项目相对路径的 `portable_prompts.json`、源二值 PNG、显式 source 点规格、独立辅助脚本、旧 GPU manifest。每个原/复制文件和 portable manifest 都有 SHA；Source RGB 原帧及全121 GPU mask序列不复制。Source种子仍是候选，目录名含 manual 不代表通过。

- LZ016 最新人工候选包：`Source种子候选/LZ016/manual_polish_independent_3bb8254f3ac7`。原提示清单 SHA `39eb039ec6f13ca27489833bc9247eadc3c2fbe561e8931bd15840bafa543c1c`；53个原尺寸二值 source种子按对象/源帧归档。新 portable manifest SHA 见 bundle。
- 同片原48静图、纠点后Hair6、Bow5原始二值候选也保存，便于回看/重修。
- 11段首裙各保存 `manual_first_cloth_6e2c358cff1d`，16/17保存 `manual_whole_skirt_first`。15已通过片另保存 coat/CF/glove、face/finger、首膝、首Hair人工种子以作方法参考，**不重新修改通过片**。
- **明确元数据勘误**：11段首裙 `source_trace.json` 的 `source_alpha_clip_threshold:15` 是遗留字段；当前实际保存脚本没有执行该alpha裁切，正确逻辑见其注释。27白楔/蓝布已证明 alpha不是材质。原trace保持原hash，勘误记于bundle；最终输出仍保持原alpha。16/17旧首裙确实用了旧 alpha55支持，后续须查薄边，不能混为同一操作。

## 未复制的全帧缓存与重新生成

以下目录均在 `丽兹素材库/.cache/sam2-local/tracks/` 下；其完整 manifest 已归档到 `边界组/仅缓存追踪清单`，准确SHA见bundle，**全121二值序列没上传**：

| 片段 | 缓存目录 |
|---|---|
| LZ016 | `LZ016/000001_000121_8414927376eb` |
| LZ017 | `LZ017/000001_000121_42aef9964c56` |
| LZ023 | `LZ023/000001_000121_c0108063d658` |
| LZ029 | `LZ029/000001_000121_cd6e9491db32` |
| LZ037 | `LZ037/000001_000121_a29249d9ae21` |
| LZ039 | `LZ039/000001_000121_6359990788df` |
| LZ041 | `LZ041/000001_000121_89d8477ea2d0` |

GPU旧输出下 `inspection/whole_skirt/pages/001..021.png` 是源RGB+单裙叠层；023已看，其余新29/37/39/41没看。16/17先前全源裙21页已看且有未修问题。上面工具按 portable新路径重跑会产生新prompt-hash输出目录；不要伪称它与旧候选逐像素一致、也不能给新hash写旧视觉检查。

## 云端下一步

1. 先读主交接/素材metadata，恢复源帧缓存、官方 SAM2/Torch 环境。保留已验收片和旧 v4。确认本地 frozen engine SHA 后再用。共享画布840基准及每片固定affine绝不能逐帧重新缩放。
2. 优先继续016：将 `工作辅助脚本` 的 own helper 复制回 `丽兹素材库/.cache/`；使用已保存的真实原坐标规格重新渲染原源网格（不是推新模型），实际核对源PNG SHA。先修53候选已确认的问题，实际看新Glove12/Face6/Fingers6/Bow5共29图。**当前53包不可直接当正确种子传播**。修精确coat torso/肩、hair/white-lapel互斥和CF91右侧小三角；新种子原像素再次看后才视频跟踪。禁止为掩盖错误扩大非裙guard或白裙蒙版。
3. 合法跟踪命令示例（`python` 使用已配GPU/SAM2环境）：

   ```text
   python -X utf8 tools/propose_sam2_tracks.py --id LZ016 --prompts 丽兹素材库/统一校色/v1/审阅/交接/边界组/Source种子候选/LZ016/修正后包/portable_prompts.json --start 1 --end 121
   ```

   示例中的“修正后包”需先真实修好并保存，当前不存在。单裙重跑可用已保存首裙 portable，但16/17有明确错误必须后修；027 `--end 145`。所有种子帧模型输出必须由已实看人工二值原像素回填并记录新manifest/hash，不能假定SAM原样复制输入。
4. 023单裙源审阅已完成，可以从保存首种子重跑并检查新源候选，随后做本片真实上部、肤色、靴子。29/37/39/41先逐页看新源候选全部121帧，再做各自角色。21/27/28/32/33/34先修首种子并真实复看，才传播；34不要造裁切缺失。
5. 导入单裙时 `tools/import_sam2_regions.py` / `tools/trim_regions_to_tracked_cloth.py` 只生成候选，检查 `--help` 明确对象及要替换/裁剪的旧region。真实皮肤、手套、CF/靴须独立，False hole不能当皮肤。一个角色中的物理孔采用同role连续 pixel-cell 行段并集；`palette_eligible:false` guard只保护裙白，不能用于遮住coat RGB孔。
6. 精修少帧原/新native（own `preview_candidate_rgb.py` 和 `render_candidate_rgba_views.py`），再正式 `tools/build_colour_library.py --images-only --ids CID`，`tools/build_colour_review.py --ids CID`。实际看完整whole/head/upper/lower每页与问题native，修则重新导出及真实重看变化页。
7. 图像实际验收后 `--videos-only --ids CID`，重新建审阅manifest绑final metadata；只在页字节完全相同且明确旧证据时复用旧审阅。人工记录写 `审阅/人工复核/CID.json`，只有完成所有N帧实看和输出后才 `status:passed`，含 metadata/review_manifest SHA、完整viewed_pages、reviewed_frames1..N、真实issues/corrections，再交root strict。

## 冻结算法及不能重复的失败

- `tools/colour_full_masks.py`：`d22084a56ee6dce8b5fd074a20044eeb57405dea0582be4e213218c6f820f2a3`。
- `tools/colour_full_palette.py`：`670440ef17ccfc05224b36fd859fd8338dcc21beb8d2a0afcd91e29d029fa305`。
- 准确CF才可启用 `cuffs_over_jacket` 等优先；不要改冻结引擎来容忍错误 source几何。
- 连续源像素cell使用 `x±0.5/y±0.5`、同role并集；旧 `y±0.45` 已实际证实横条，弃用。
- 不将不同外轮廓点列按序跨30帧线性插值；其起点/绕向/数量不对应会掏空衣服和手。使用真实源种子、直接跟踪/独立拓扑、全帧实际验收。
- 最大连通裙布不是通用规则；两膝之间被腿遮断的真实后裙碎片必须保留。
- 暖色不能全局当肤色，会接金纹、棕靴高光；蓝色不能全局当靴子，会漏后裙/发尾。
- 原 RGB、PNG/mask SHA 的程序自洽不能替代真实材质界线的视觉检查。渲染完成、模型分数高、首5锚漂亮均不能批准全片。
