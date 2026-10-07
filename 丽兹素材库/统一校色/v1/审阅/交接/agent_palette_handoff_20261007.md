# Palette 分组交接（2026-10-07，用户要求立即交接并上传）

**已停止新增 GPU、传播、渲染及校色导出。当前没有任何本组运行 session，无需终止进程。** 已验收文件冻结；未验收候选保留供云端继续，不将候选计入交付。上传由 root 统一执行，本组未执行 Git。

## 本组已验收并冻结：6 段 / 654 帧

| 片段 | 帧数 | 实际复查与独立核验 |
|---|---:|---|
| LZ003 | 97 | 全帧实际复查，root strict passed，冻结 |
| LZ005 | 121 | 全帧实际复查，root strict passed，冻结 |
| LZ010 | 121 | 44 页整体/头部/上部/下部实际逐页看；14 姿态 28 张局部实际看；root strict passed，冻结 |
| LZ019 | 97 | 36 页及 11 姿态 22 张局部实际看；root strict passed，冻结 |
| LZ038 | 97 | 全帧实际复查，root strict passed，冻结 |
| LZ042 | 121 | 全帧实际复查，root strict passed，冻结 |

这些片段的最终逐帧 PNG、保护蒙版、透明 WebM/预览视频、metadata、人工复核、全帧审阅及算法快照均位于 `丽兹素材库/统一校色/v1`。精确 config/source metadata/final metadata/review/manual SHA256 全部保存在同目录交接包的 `clip_bindings.json`，不要重新修改已通过片段以更新说明文字。

LZ010 最终 bindings：

- config：`56f9a4bfc98f886d78f979463f41baae809530f0ac4361ef1a26459317da3782`
- metadata：`7040e7f2adb2c72fdde9db04194372ac83209d2dd42493d1cf178fc61766e14b`
- review：`1ac5e2fd96210bd69ba15d2124699beaffe9cff35600aad34190d55bd861e9a3`
- manual：`e06d7ebc9b082e0501db2d0712bb9e3ae9e97773afa72ee622221c656a9e5ab1`

010 最后清掉第 7 帧两块误作手套的真靴筒小岛、第 113 帧两块误作上衣的真靴边小岛。最终输出只变 7/113、发表 mask 只变 113；改变的四页全部实际重看，其余 40 页字节相同并显式复用旧实看证据。原 24 张局部字节相同，新增 7/113 四张局部实际看。对应旧审阅 manifest/实际记录/native manifest 已保存到交接包，可解释最终人工记录的旧证据重新绑定；**程序保护自洽不替代实际材质边界核对。**

## 未验收：LZ020 / LZ024 / LZ026，共 291 帧

### LZ020（97 帧）

动作：正面 → 左侧走步 → 背面 → 右侧 → 正面；完整转身、腿交叉。已实际看原源姿态 `1,12,24,36,48,60,73,84,97`，原图坐标网格、若干头/手/靴近景以及全部 **87** 张初始 Source SAM 静图候选。先前口头称 86，最终 manifest 实际数量是 87，记录已按 87 校正。

**当前未运行视频传播，未导出任何正式统一校色 PNG/视频，未写人工 passed。** 现有 `材质标注/LZ020.json` 还是粗地标初稿，不能直接正式导出。SHA `b3e8cd1d1b516529eed580b7e26062797e2b1a5f6b26a3f288401cb302c045f8`。

最新候选分三层，不能混淆：

1. 初始静图：`.cache/sam2-local/prompts/LZ020/image_10df3613e1cd/`，87 个 binary mask、`prompts.json`。manifest SHA `3c70349cc5e9b62918a9aee803b940e8728a71b66fa5549618130305a9072e43`。**全部 87 张对应原源/候选对照已实际看**，但有明确漏选/错选；实看记录 `.cache/统一校色/020_actual_raw_source_review.json` SHA `816a32b8e0997e45d30a231fcbca6ac366e73addff8000c0b11a2e5a327178ce`。
2. 第一轮 CPU 精修初稿：`.cache/sam2-local/prompts/LZ020/polished/`，9 姿态 × 10 对象 = 90 binary masks。48 帧 bow 与 knees 明确空 mask；60 帧 bow 是独立细白领候选。manifest SHA `942f96e9cacea2f845c0d751c00e10b16395b12231fcbdce492ebcda02b81062`。**仅 source 1 的 face/hair/bow/cuffs/jacket 五张最新对照已实际看，其余 85 张最新候选尚未看。已看的五张也发现问题，当前 90 种子绝不能直接传播或验收。**
3. 随后的局部袖口辅助：`.cache/统一校色/020_cuff_assist/` 和 `.cache/统一校色/material_refinement/LZ020/*_cf_assist_*`。15 个独立袖口局部轮廓对照全部实际看，另实看 1 双袖口、24 加宽袖口、36 袖口、48 双袖口的 7 倍原源坐标图。辅助 `candidate.json` SHA `bd3a15617b8a1a07181477e82977af16e873cf18b383ec844581fc7dcd470d52`。**尚未合并进 polished；局部 GC 也不是真值。**

必须继续修的真实部位：

- 1/97、84 额头/眼区初始 face 漏保护；36 耳/颈初稿漏保护。polished1 虽补额头和眼，继承 raw face 的耳旁少量发面支持仍须清掉。48 只见耳，真实暖色源坐标约 **289,150**；不能把耳下长发当皮肤。细头部 ROI 的暖色 CC 只作辅助，实际眼/颈/发边仍需视觉确认。
- 初始 24/36/73 蓬袖顶部大面积漏 coat、48 背肩漏 coat；polished 的局部 GC 刚补但这些最新姿态尚未实际看。上衣不能靠整体人物 bbox 推断。
- **polished1 袖口轮廓明确侵入近侧手套且仍漏另一侧灰紫回折面。** 须改为原源实际袖口边界。局部辅助 24 漏整个灰侧；36 辅助选到旁边背景小片；48/60 回折上缘、73 深侧和钮附近有漏/孔；12/84/97 辅助基本跟随，但末端暗线仍要逐像素确认。CF 开口中露出的紫袖是上衣，不能用外轮廓实心填掉。
- polished1 hair 仍把真实白领/白襟窄边当发，bow 局部候选又漏部分真实领结。需要依真实前发卷和白领边界拆开；60 仅露细白边且许多白像素原 alpha 已为 0，不能从正面复制领结，也不能补 alpha。
- 36 远垂手原 SAM 全漏，CPU 初稿补手仍待实际看；1/12/73/84/97 原 glove 混裸指。手指与裙布暖光须在明确小 ROI 中区分。
- 36 原棕靴角色漏蓝色靴筒，48 棕靴暗侧漏，60 棕靴尖漏，73 后靴上缘漏。CPU 初稿仅局部补候选，未完成实际复查。原片自身靴色会变，不能用原片蓝/棕 HSV 决定身体身份。正面身体右棕/左蓝、背面屏幕顺序反转；交叉时沿动作逐帧追清。试过 LK 点探针，但 12 帧前全部失去双向置信，**已弃用，不能当身份依据。**
- 后裙真实蓝内层和分离布片初始多处漏：84 片段后裙漏大片，36/60 也有冷色漏。膝的亮/暗皮肤原候选常漏。CPU 精修用了明确姿态的下裙 envelope 加源 alpha 再减独立材质，只是待审候选，必须逐源看，防止宽范围吞手/膝/靴。不要用最大连通块删掉被腿分隔的真布。
- 尚未做完整显隐金属钮保护，尤其近中性灰白钮核不能只用 HSV 金色候选。

### LZ024（97 帧）

仅粗地标初稿；真实源五姿态 `1,24,48,73,97` 已看，尚无 SAM/正式统一校色/全帧最终人工审阅。config SHA `db16615dbc0a5756ac62b2a590fc15e3d86bb9b0e739d6bd2a53bd3003299796`。动作有双手抬裙、屈身行礼、膝靴交叉，后段头下低。手夹裙边、前后遮挡、指尖和真实腰尖、脸/领带在低头后必须新画，不能用正面模板插值覆盖。原图基准头顶约：1 `(642,59)`、24 `(600,44)`、48 `(644,48)`、73 `(629,121)`、97 `(629,123)`；这些是观测地标，不是精确材质真值。

### LZ026（97 帧）

仅粗地标初稿；已看真实源锚并补中间动作地标，未做 SAM/正式统一校色/最终全帧人工审阅。config SHA `20cb9d9ff9f6f4f54dcf50f6e969f179373777822ee22bc31ed03ffa84fed205`。招呼 → 左走 → 正面 → 双手藏背后；远手出现/消失须实际显隐拆分。73/97 真实手隐藏，不凭空造手模板。原头顶约 1 `(931,69)`、24 `(853,72)`、48 `(706,70)`、73 `(638,67)`、97 `(647,67)`。

## 非 cache 可上传交接包

目录：`丽兹素材库/统一校色/v1/审阅/交接/palette_resume_bundle_20261007/`。

- `payload_manifest.json`：226 个可恢复小文件，合计约 1.53 MB，逐文件 SHA/原位置/大小；无 >100 MiB 单文件。
- 保存 020 raw87 / polished90 binary种子、原 prompt manifests、明确原源点 spec、局部15袖口 JSON和辅助9帧binary、相应 CPU helper/小记录、pending 020/024/026 config 快照。
- `LZ020_current_state.json` 精确列出已看五张最新候选与未看85张；状态是候选，**不是验收**。
- `clip_bindings.json`：9 个片段当前精确 bindings；6 个 passed、3 个 candidate。
- `source_cache_hash_reference.json`：020/024/026 每帧原源 PNG/native alpha SHA 参考。**没有复制 `.cache/frames` 或 `.cache/alpha` 本体**。
- `actual_viewed_current_diagnosis/` 保存最新已看的五张 Source1 诊断对照，展示待修问题；不是校色交付。
- 010/019 已通过审阅的必要旧证据 JSON 已收进 payload；已通过交付本体仍在正常统一校色目录。
- `restore_small_candidates.py` 只恢复小标注到原缓存相对位置，遇到现有不同 SHA 会拒绝覆盖；同时产生 cloud 路径正确的 `prompts_portable.json`。不会推理/渲染/导出/更改 alpha/验收。

## 云端续做顺序及依赖

1. 先读 root 主交接、`索引/assets.json`、`transitions.json`、各原透明 `metadata.json`，核对源片/全帧/固定变换。冻结 passed 六段及已确认的 v4 三样片。
2. 在项目根运行 `python tools/restore_source_frames.py --out 丽兹素材库 --ids LZ020 LZ024 LZ026` 恢复忽略的原源 PNG；对比交接哈希，必要时比较解码像素/PTS，但不要绕过 SHA 守卫。
3. 恢复 native alpha 需要原 isnet-anime 模型与原抠像配置/清理方式。工具 `tools/matte_characters.py --mask-only --ids ...` 可重建 cache；原模型 MD5 为 `6f184e756bb3bd901c8849220a83e38e`。平台/ONNX provider 改变可能带来差异，**先与 native-alpha SHA 参考核对，不覆盖既有透明交付/metadata，不以逆缩放最终 alpha 冒充原 alpha。**
4. 在项目根运行 `python 丽兹素材库/统一校色/v1/审阅/交接/palette_resume_bundle_20261007/restore_small_candidates.py` 恢复小候选。旧 prompt 原件含本机绝对路径，云端使用重定向后的 portable 文件；保存原 manifest binding。
5. 原 Source mask 对照图可按保存的 binary 与 prompt `source_crop` 重建。先修020 Source1已经明确的 CF/发白领/face问题，再实际看完其余85张最新候选，逐姿态补完整真实材质；原始87张已看只能证明旧版的问题，不能替最新90张通过。
6. 只有全部修后的种子实际看过，才用本地 SAM2.1 tiny 或可用 GPU 环境运行：`python tools/propose_sam2_tracks.py --id LZ020 --prompts <实际修正并核验的portable_manifest> --start 1 --end 97`。这是源边界候选，不是 RGB 引擎；禁止把未审 polished直接当真值。
7. 将实际修过的逐帧候选导入 `tools/colour_full_masks.py` schema 独立 config（source metadata SHA绑定、每帧 topology/显隐/skin/白领/金属支持）。`tools/import_sam2_regions.py` 只是候选导入，旧错误NS guard要按真 cloth 修剪；保持固定像素引擎，裙白调用冻结 `whiten_fold_layers`。
8. `python tools/build_colour_library.py --ids LZ020 --frames <关键帧>` 先 ignored draft 实际高清比较。修完后 `--images-only --ids LZ020`，再 `--videos-only --ids LZ020`；`python tools/build_colour_review.py --ids LZ020` 生成整段四视图审阅。97帧36页全部实际看、关键姿态原尺寸看，改动页必须重新实看；人工 status只有这以后才可passed，并由另一人/agent运行严格核验。
9. 024/026 依同样完整真实源标注 → 候选 → RGB → 全帧 actual QA → strict 独立闭环顺序，不能拿粗初稿直接批量导出。

CPU 依赖：Python/numpy/opencv/Pillow/PyAV；原工具若用 Windows `C:/Windows/Fonts/msyh.ttc` 或 consola 字体，云端先解决审阅字体路径，不能为适应平台改冻结 RGB 算法。SAM 官方源码/模型 provenance 小 JSON 已在包中，隔离 Windows runtime/模型二进制不上传；云端另准备对应官方环境。像素引擎 SHA：masks `d22084a56ee6dce8b5fd074a20044eeb57405dea0582be4e213218c6f820f2a3`，palette `670440ef17ccfc05224b36fd859fd8338dcc21beb8d2a0afcd91e29d029fa305`。

**交接停止点：没有当前运行进程、没有020传播、没有020正式交付、没有024/026精修完成；以上候选均未验收。**

## 上传打包修正（Root）

恢复包中的payload/.cache目录被Git忽略，Root改为payload/cache_files，并更新payload_manifest.json的包内路径；library_relative_restore_path保持不变，226成员逐文件原SHA均复验相同。原清单另存payload_manifest_original_windows.json。该修改仅为上传打包，不运行任何候选或改变验收状态。
