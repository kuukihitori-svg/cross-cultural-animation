# LZ020 停止点（2026-10-08）

用户最新范围是“完成 LZ040 后就停止”。本组已停止 LZ020 的推理、校色、导出和新审阅，只保存交接。最后一次文件打包 session 80567 已正常退出；本代理无运行中的 GPU、RGB、导出或打包进程。LZ020 **未验收**，应纳入剩余任务。

最新候选 config 为 `统一校色/v1/材质标注/LZ020.json`，SHA256：
`a606340587f6ab7053d935c6662e27cfb9457f1aab9ef70501238ee7ca10c565`。
最新草稿 metadata SHA256：`190c4cc74902aa4fabda57cd9b87cccf0347f93be0659350d82aefc92e31f7b9`。

## 已完成和未完成必须分开

- 原 Source 97 帧的头部/上部/下部 51 页、旧靴连续轨迹 17 页、新 closure 下部 17 页均实际看过；记录已打包。当前 Source 下部页先于另记的 27/40 前脚小岛修正，不能假称最终 RGB 全97帧已看。
- 原11对象×9姿态的 Source 种子已实际看；独立内裙9种子和97帧传播已做。种子仍是候选，后续 RGB 暴露了12/36边界问题，不能作为真值直接验收。
- 目前只有 `1,12,24,36,48,60,73,84,97` **9张 RGB 草稿 PNG**。最新 native 对照 **头部9张和下部9张实际看过，上部9张尚未看**。文件全部保存，状态在 `LZ020_stop_state.json` 逐张区分并绑定 SHA。
- 正式97帧 PNG、正式 metadata、正式视频、最终四视图全帧审阅、人工 passed、独立 strict：**均未完成**。任何现有 Source 页或保护断言都不等同最终 RGB 验收。
- LZ003/005/010/019/038/042 已 strict 通过并冻结，未改动。024/026 本次未开启续做，仍见旧 `agent_palette_handoff_20261007.md` 与旧 `palette_resume_bundle_20261007`。

## 靴子身份已经落实到的地方

当前97帧 Source 候选已在9–18、65–97换回物理腿身份：身体右腿棕、左腿蓝。9–18的近侧原靴筒为蓝，原片生成的棕鞋面按同一物理腿统一蓝；root 已实际查看并确认。27/40的前脚脚尖/鞋底小岛已修，28本来正确，移动像素为0。最新9个下部 RGB 对照显示整靴与鞋面统一且保留褶皱，但完整97帧 RGB身份仍待实际核对。

原片8→9有姿态突变，已记录且保留；本处理没有修复动作。原片 alpha=0 的缺失/裁切/水印洞仍保留，不能为了看起来完整补造 alpha。

`dark_leather_reference=true` 为020显式启用。独立 `tools/colour_dark_leather.py` 及 builder 接入已经 root 代码审核；它在真实靴域局部映射暗色、保原 Lab L、靴外零变色。原5个冻结像素引擎未改，旧验收段字节不变。算法快照精确6文件 SHA见状态 JSON；默认无此flag的片段仍走原5文件。

## 停止时仍待修的明确问题

1. **12帧**：左前裙白/灰面被错误内裙起线在 Source y≈541 横切染紫；真实前裙底缘在 y≈575–580。已实看5倍原源坐标图，参考实读点 `(759,579),(773,579),(786,577),(799,576),(808,573)`。需在新版本内裙种子按真布边重画，不能继续旧 y538/541曲线。
2. **36帧**：旧修正把 Source x465–529、y592做平切，仍制造横线。真实白裙卷折边是曲线，实读点已写状态 JSON，约从 `(376,578)` 经 `(452,576),(464,592),(496,586),(519,594),(530,598)` 至 `(568,577)`。真裙褶、两膝之间内布与膝的暗皮肤必须分别标清。
3. **73/84帧**：旧局部暖色膝组件把膝上少量金色裙纹也当皮肤保护，白裙上留棕色锯齿条。需依真实裙布/皮肤边界裁掉错误膝支持，把这些布像素恢复裙支持；暗膝阴影保留，不能全局按肤色猜人体。
4. **60帧**：最左裙褶有少量残余深色点，疑为真实布域漏盖与原 alpha 洞共存。应对照源 RGB、alpha 与材料边界，只补真布支持。
5. **36袖口及全部9帧上部**：窄侧回折袖口新多边形已写候选，但这次最新上部 RGB 尚未看。还须检查白领/发丝/上衣/金钮相互污染，不能从头部9帧看过推断上部通过。

## 交接包内容与绑定

`payload_manifest.json` 保存1559份文件、40,164,324字节打包内容，每份的原库相对路径、原 SHA、包内路径和包内 SHA。三个工作 recipe 与当前 canonical 以 gzip 保留原始字节并已逐一恢复校验；最大未压缩当前 JSON 约42.9MB，压缩后小于100MiB。

包含：13材质×97帧当前 Source 二值；原11角色×9源种子、独立内裙9种子及 prompt；关键 helper 原件；旧/新 Source 审阅记录与当前17实看下部页；内裙/原11角色 tracking manifest；最新9 RGB草稿和27 native对照；4张已看 Source 坐标图。

原始 `.cache/frames`、`.cache/alpha`、GPU runtime、模型本体没有复制。Source视频保留，可按项目原工具重新解码；原生alpha重建需要原 isnet-anime 配置与模型，必须比对原SHA，不能逆缩放最终alpha冒充Sourcealpha。模型来源、repo commit、checkpoint SHA、Torch `2.7.1+cu128`、本机RTX5060记录在打包的 SAM tracking manifest。云端依赖路径不同，prompt中的本机绝对路径需依据manifest重定向；不能未经检查直接运行原prompt。

精确状态 SHA：`3f3e18b1a8d14302ae8a608f09683f41bc805e83552a5daca2eaf1474fc7368b`。
打包清单 SHA：`d9e2a68272fe272ce0921d0f48da72ddde3d0b6ba0ab407e596597753d659257`。

## 用户以后明确恢复执行后的最小工作单元

首先逐张查看已有 `020_closure_native/*_upper.png` 九张原/new对照，并修 Source12/36内裙与73/84膝上沿。保存**新候选目录和新SHA**，不要盲跑旧 helper 覆盖已看证据。旧 `020_closure_build.py`、`020_inner_finalize_seeds.py`、`020_inner_merge.py` 会重写现有候选，而且包含已知错误的内裙平切，必须先做新版本修正。

新内裙种子全部实际看过且prompt绑定后，GPU与主代理排期，一次仅一个SAM模型：

```powershell
& '丽兹素材库\.cache\sam2-runtime\Scripts\python.exe' -X utf8 tools/propose_sam2_tracks.py --id LZ020 --prompts <新版本完整prompt路径> --end 97
.venv\Scripts\python.exe -X utf8 tools/restore_exact_sam2_anchors.py --track <新返回的track目录>
```

这是下一次传播的依赖示例；新prompt**尚未制作，当前旧prompt仍有上述错误**。候选整合后，只020进行9锚新RGB草稿与全部head/upper/lower实际复看：

```powershell
.venv\Scripts\python.exe -X utf8 tools/build_colour_library.py --ids LZ020 --frames 1 12 24 36 48 60 73 84 97
```

九锚实际通过后，才可 `--images-only --ids LZ020`；再生成正式四视图审阅，97帧36页及问题近景全部实际看；修改后受影响页重看。视频 `--videos-only` 后绑定最终 metadata/review/manual SHA，最后由另一agent运行 strict。用户恢复前不执行以上处理，当前没有程序自动继续。
