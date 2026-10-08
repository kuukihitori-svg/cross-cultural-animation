# LZ016 停止点与恢复说明（2026-10-08）

用户最新要求完成 LZ040 后停止。本组已停止 LZ016 推进，**LZ016 未验收**。LZ015 冻结未改，其他12段没有新增处理；其状态仍见旧边界组交接。没有 Git、上传或共享入口/进度修改。

## 当前真实输出

- 正式透明 PNG：121/121，`人物透明序列/LZ016`；metadata 状态 `images_exported_video_pending`，尚无本轮视频或最终人工 passed。
- 正式配方 `材质标注/LZ016.json` SHA256 `bfaac88e89db56b6926231523e0be06e14632a4f880f9fae0daa2d42ab40246a`。
- metadata SHA256 `6a86c0e5cbda18ce4a91dbc890bb73ad5c4c8bdc76d3b63c5cc54d1d4ffc23c8`。程序确认全121帧 alpha、透明RGB及固定变换保持；这是像素合约，不能代替视觉验收。
- 全帧审阅生成器 session 60240 已正常退出0，whole/head/upper/lower共44页已生成。manifest SHA256 `681347baff524c7d2102f190f26e79eb89614912737418c6dc7b1ad547805198`；**44页均未实际查阅**，没有伪造全帧通过。
- 当前无本组运行中的 GPU、导出、渲染或审阅进程，无需终止。

## 实际完成的修正与证据

- 43–48 真Source左袖口原尺寸全部实际检查；46缺顶环已修到v2，后续Source像素未改。
- 65 前发卷Source修到v3，真脸/眼/领边保持独立保护。该新正式head65仍需RGB原尺寸复看。
- lower 全121Source/21页已实际看，24个真实膝/靴种子实际看；只清除7帧 y<400 的1–2px头部假皮肤岛，真腿/靴不变。
- 旧v4 RGB草稿25张实际检查后被拒绝：1/31/121冷色外裙褶漏盖。新独立真Source裙布v3只在已明确裙形24px邻域内补布，扣真实上部/腿/靴，12张Source native实际看。
- v7 RGB有18张明确已看native：upper 1/31/43/46/48，lower 1/31/43/46/48/50/61/65/75/91/95/121，whole1。冷外褶白/淡紫，膝/靴和上衣分界保持；**关键帧不代表全片通过**。最后工具截断的head65/upper65/91/50/95保守不计入已看。
- 所有实际证据与SHA在 `审阅/人工复核工作/LZ016_*`，新增选帧记录 `审阅/人工复核工作/LZ016_candidate_rgb_v7_selected_review.json` SHA256 `4f998f227f612704454c6decf411c7136779e93e82c3c5e1de2ef8860e9da429`。正式44页的已看覆盖为0。

## 最新Source候选（本机缓存仍在）

| 材质 | `.cache/sam2-local/tracks/LZ016/` 下目录 | manifest SHA256 |
|---|---|---|
| 上部9角色 | `000001_000121_7d3261ad15f6_manual_seed_exact_physical_head_scope_face_material_scope_local_seams_v3` | `5dc23cdff2d5e400259df6179881821d25083351d5c5a48358659cf1dd5fb75d` |
| 膝/靴4角色 | `000001_000121_ff6c6fa99dc3_manual_seed_exact_physical_lower_scope` | `f3c72485be26b3c8c2a3ba59b984caf0fc56c55e53bd20405db9bb199ef3e07b` |
| 裙布 | `000001_000121_8414927376eb_physical_outer_cloth_v3` | `31b4ef0395a75562f763741010943c7f08124d0c0e1baf344b375cbe855ded5e` |

所有121帧已写成独立Source几何，`flow_strength=0`、单帧active range、连续pixel-cell `x±0.5/y±0.5`同角色并集；不依靠30帧不同轮廓顶点插值。当前配方已经独立可渲染，不必为重现现有121PNG重跑SAM。

## 剩余工作与准确恢复顺序

1. 读正式metadata、当前配方、生成审阅manifest，并核对上述SHA。先实际看 `审阅/全帧/LZ016` 全44页（whole/head/upper/lower各11页）；特别看连续43–48 CF、65发卷、50/94/95手指、75转背、91膝间后裙与所有冷外褶，不仅比较程序保护区。
2. 对发现问题追原尺寸Source/原RGBA/新RGBA，修改本片独立几何后重新导出。冻结引擎/通过21片/原片不动。只对改变的新页重新实际看，字节一致的旧页证据才能显式复用。
3. 图像全帧实际看且无待修后再执行：

   ```powershell
   & '.venv\Scripts\python.exe' -X utf8 tools/build_colour_library.py --ids LZ016 --videos-only
   & '.venv\Scripts\python.exe' -X utf8 tools/build_colour_review.py --ids LZ016
   ```

4. 审阅manifest会绑定视频收尾后的新metadata。仅页SHA完全相同可明确复用实际视觉证据。最后写 `审阅/人工复核/LZ016.json`，status passed、final metadata/review SHA、实际44页与全部121帧及真实问题/修正；再由root独立严格核验：

   ```powershell
   & '.venv\Scripts\python.exe' -X utf8 tools/audit_colour_library.py --ids LZ016
   ```

若需重导图像的准确命令为 `tools/build_colour_library.py --ids LZ016 --images-only`，随后 `tools/build_colour_review.py --ids LZ016`。现有121正式PNG不需要无故重导。当前 `dark_leather_reference:false`，选帧实际靴色已经身体右棕/左蓝；不能为掩盖边界问题启用深靴适配。

## 非cache恢复包

`审阅/交接/边界组/LZ016_20261008/bundle_manifest.json` SHA256 `32411652be7f2462e8f4229426179c52fbf3c76da4e9bca1765aa940f4902354`。保存当前Source关键帧种子、最新三个追踪manifest、必要helper和实际证据小文件；不复制大量Source/GPU全帧缓存。正式14MB配方已在正式目录，含121帧独立源像素几何，因此可从保留原视频/素材PNG恢复渲染。

本文件替代旧交接中LZ016的旧阶段描述；其他12段保持旧报告，不宣称完成。恢复工作须先获得用户新的继续授权，当前停止。
