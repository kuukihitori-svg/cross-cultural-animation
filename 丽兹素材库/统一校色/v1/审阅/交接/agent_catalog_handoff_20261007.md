# Catalog 组暂停交接（2026-10-07）

应用户要求立即停止继续渲染、GPU 与批处理。当前无运行 session；未做 Git。以下候选未验收，不得计入已完成进度。所有哈希、源页实看范围、已冻结文件绑定与包内成员详见 `catalog_handoff_inventory_20261007.json`。

## 已验收并冻结的 9 段

LZ002/004/006/007/008/011/012/013 各121帧，LZ018为97帧，共1065帧。每段已实际查看全部 whole/head/upper/lower 高清对照页及重点原尺寸细节，生成视频并完成元数据重绑定；Root 独立 strict audit 全部通过。不要修改或重导这些段。正式 `人物透明序列`、视频、全部材质标注与 `审阅/人工复核` 为交付。表中 SHA 以 inventory 为准。013/018 close-review 缓存脚本只供阅读方法，绝不重新运行于冻结段。

## LZ022：正在重做，未验收

121帧，Source1280×720。Root 的新 whole-skirt 源候选已导入当前 canonical；root 实看121帧的证据在 `审阅/人工复核工作/LZ022_source_whole_skirt121_review.json`。30个人工上半身源种子（1/31/46/61/121 × 白领结、左右袖口、左右手套、上衣）已实际逐个查看及手工修改。六对象121源追踪已结束，提示帧用真实人工源二值种子精确回填。旧 bbox 错误上衣覆盖脸部的问题已移除；原先37–56下降手套被白裙涂白已在9个旧草稿近景实看中改善。

当前 config 是候选，含逐帧 exact source pixel rows 与 actual_upper/actual_whole_skirt，约108MB；由 Root 在交接目录做 byte-identical gzip。不得拿旧正式视频/旧正式 metadata 宣称它已通过：旧正式输出绑定的是旧配置。最终 config SHA 在 inventory。

最后实际看过：旧9帧 upper；旧5帧 head 与 lower（1/31/46/61/121）；30个最新人工上半身 Source seed；15个脸/裸指/金钮 Source 保护图及扩展脸部 ROI 的5个 Source 图。额头/颈部、46裸指、54低饱和金钮高光发现误染后已做最后一轮局部保护修正。最新9个草稿已渲染正常结束，但**尚未实际查看**，不能判断这次修正已成功。

仍待处理：Source31膝间后裙竖条与Source61/121靴间后裙灰蓝块；源裙候选漏盖叠加旧粗 skin/boot 保护范围，需手绘实际后裙/双膝/靴筒边界。不能只加白覆盖矩形。肤色区域必须限于真实原源腿/手 ROI，不把裙内金纹识别成皮肤。最新脸保护 warm cue 尚需实际 RGB 核对完整颈部和中性高光。

本次结束的短 CPU session：88616（face/finger/gold源局部修正）和83444（9草稿渲染），均 exit0。曾在脚本写 config 未完时提前启动的一轮草稿被引擎 SHA 守卫拒绝，已等待脚本结束再正常重导；该失败不算交付。

## LZ025：源裙候选实看完，未导入/未验收

121帧，`000001_000121_a2ccef3ef0cc_source_seed_exact` 的11页 Source 原图/裙候选共121帧全部实际看过。发现54/67附近袖口孤立误选及104白领小误选。先依据真实材质局部删除；不能简单删除所有孤立连通域，因为后裙有真实独立区域。手13–15刚露、26/31袖口转折、91/121手遮挡的旧上半身几何仍未全新校验。当前 canonical 仍是 Root 交接时的旧候选，仅保留 source face/knee/boot 改进，不代表通过。

## LZ036：源裙121实看完，手部仍待重做，未验收

121帧，`000001_000121_c98bfd2265b8_source_seed_exact` 的11页 Source121现已全部实际看过。51–60及110有袖口/头发的小误选，61–75膝间后裙候选有碎点，需要原尺寸判断真实后裙并补齐，不可盲删。

独立手部4对象 Source1–31候选位于 `000001_000031_af70489a6a46`，16/21是 Root 人工真轮廓。Root 只看过其手部page004（19–24），本 agent 尚未实际看该手部6页，也未导入。小背景/指尖/袖口边仍有已报告问题。31之后所有袖口/手/遮挡仍须独立确认。当前 canonical 未因本轮 source-only 查看而改变。

## 可移植小文件与缓存恢复

`catalog_022_025_036_source_candidates_20261007.zip` 保留 5 个源追踪包的二值候选/原 manifest、真实 Source 人工种子与原 prompt、最新022工作脚本、Source inspect/grid、旧问题草稿放大图、025/036 Source 页 manifest。PNG工作对照中旧问题图不是最新9草稿的验收图。ZIP 不含原片、原源帧、GPU runtime/checkpoint/依赖，也不含正式 PNG 视频。025/036 configs 与22旧备份另有无损gzip；22当前 canonical 大配置由Root单独归档。

ZIP成员均是项目相对路径，可验证 inventory 后恢复到新 checkout 的同相对目录。原 manifest 内有旧Windows绝对路径；保留原字节用于证据绑定，运行前应另建 runtime prompt，把 mask_path 改为新机器实际路径，并明确记录旧/新 prompt SHA。不要改原 manifest SHA后却继续假称相同 tracking prefix。已有追踪可直接读保留的相对 candidates.path；无需为了复制缓存而重跑模型。

`.cache` 原目录不会上传。若恢复源帧，应从 `索引/manifest.json` 绑定的原片通过现有 tools 重建，逐一核对候选 manifest.inputs.original_source_sha256，保持原始帧号。不得重新按每帧高度缩放；原 normalized RGBA 与 metadata 保持固定变换。模型/ffmpeg/字体在Linux云端需安装等价依赖，Windows字体路径需做新脚本配置；冻结输出不重新生成。

## 下一步依赖与命令

1. 读本报告、inventory、片段metadata与当前config；恢复Root gzip的22原字节，恢复本ZIP小候选，并验证所有SHA。022当前 config 已含源121 upper/skirt，不要再直接运行022_apply_actual_upper.py：它从旧backup重建并会覆盖最新face/finger/gold，且带回曾剔除的两个空region。该脚本只供阅读。
2. 重建 Source 缓存，确认输入SHA。先实际看022最新9个草稿 RGB（恢复包只留最新draft metadata，草稿PNG需重新渲染），再细修后裙/真实双膝/靴。最后完整121 images-only→四区域44页逐页实看→重点原尺寸检查。
3. 025/036先改 source skirt false islands/真实rear cloth，再做独立源上衣/袖口/手部种子及必要跟踪。不能沿5锚点同形插值忽略手显隐。任一候选都不自动标 passed。
4. Windows现有 CPU 命令（云端换自己的python）：`python -X utf8 tools/build_colour_library.py --ids LZ022 --frames 1 16 31 38 46 54 61 91 121 --force`；确认关键RGB合格后 `--ids LZ022 --images-only --force`；`python -X utf8 tools/build_colour_review.py --ids LZ022`。025/036同理。
5. 实际看完全部44页及重点native后记录旧manifest/metadataSHA与每页SHA，再 `build_colour_library.py --ids CID --videos-only`，重建review，确认所有页/PNG/mask字节完全相同，写明确 metadata rebind 证据。人工记录 `status:passed`、reviewed_frames1..121、完整viewed_pages哈希、实际issues/corrections；Root独立strict通过才冻结。不要仅靠保护RGB等于原版推断实际材质都准确。
6. 引擎冻结SHA：masks d22084a56ee6dce8b5fd074a20044eeb57405dea0582be4e213218c6f820f2a3；palette 670440ef17ccfc05224b36fd859fd8338dcc21beb8d2a0afcd91e29d029fa305。Source像素行矩形必须x±.5/y±.5同region union；±.45造成RGB横缝。精确袖口可使用三种cuffs_over_*开关；粗袖口不得启用来覆盖真实发/上衣。

停工后只生成交接文件；此报告与包未把任何候选认定为完成。
