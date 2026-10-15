# 十组汉字／日语训读：64通道合成内言语 EEG

**全部为合成模拟，非实测。** 本包真实受试者为 **0人**；每词每条件的8次是独立 Monte Carlo 随机实现，**不是8名被试**。波形用于自看影片和交互展示，不能作为中日语言、文字系统或脑区差异的研究结果。

## 先看

- 双击打开 [index.html](index.html)：数据嵌入页面，可离线切换词条和通道（展示第1次模拟重复），不需要网络或本地服务器。
- [60秒1080p合辑](https://raw.githubusercontent.com/kuukihitori-svg/cross-cultural-animation/refs/heads/delivery/1008-full-migration-20261012/deliveries/1008-full-migration/eeg-synthetic64-20261016/previews/synthetic-10words-64ch-1080p.mp4)／[60秒720p轻量版](previews/synthetic-10words-64ch-720p.mp4)：每词6秒，10词依次播放。
- [十组总览](figures/10words-overview.png)；每组64通道图、8通道细节图和单词视频的相对路径列在 [manifest.json](manifest.json)。视频与静态图展示第1次模拟重复。

完整下载包位于 `downloads/eeg64-SYNTHETIC-film-and-data.zip`，包含离线查看器、20张词项图、十词总览、720p合集、10个逐词1080p短片、全部NPZ／CSV／EDF数据及生成脚本。1080p合集单独下载；已嵌入网页的 `viewer-data.json` 和两张重复的展示截图不再放入压缩包。

## 指定读音

| 编号 | 汉字 | 普通话 | 日语训读 | 日语拍数 | 固定含义 |
|---|---|---|---|---:|---|
| 01 | 海 | hǎi | うみ | 2 | 海／海洋 |
| 02 | 山 | shān | やま | 2 | 山 |
| 03 | 水 | shuǐ | みず | 2 | 水 |
| 04 | 火 | huǒ | ひ | 1 | 火 |
| 05 | 空 | kōng | そら | 2 | 天空 |
| 06 | 雨 | yǔ | あめ | 2 | 雨 |
| 07 | 花 | huā | はな | 2 | 花 |
| 08 | 月 | yuè | つき | 2 | 月亮 |
| 09 | 雪 | xuě | ゆき | 2 | 雪 |
| 10 | 石 | shí | いし | 2 | 石头 |

拼音、假名和训读分类有词典来源，详见 [词项核验](research/word-review.json)。空限定“天空”、月限定“月亮”、石限定“石头”。这些是同形汉字的指定内言语条件，未声称各项的词频、多义性和加工难度严格等价。日语拍数也不等于测得的心理发音时长。

## 数据与模型

同一 BioSemi64 标准模板、同一通道顺序、同一 `head` 坐标系用于两种条件。64列代表头皮**传感器**，不是64个皮层源；坐标是模板位置，不是个人头部测量或脑区定位。通道、坐标和单位见 [channels.tsv](data/channels.tsv)。

采样率256 Hz，每段1280点，精确时间窗为 `[-1,4)` 秒：`[-1,0)` 是模拟基线，`[0,3)` 是模拟任务，`[3,4)` 是任务后展示。0秒为模型提示事件，不是测得的心理默念起点。视频每词6秒的展示时长不改变数据采样率。

模型在传感器层混合有空间相关性的背景节律、任务包络及独立噪声，使用固定种子 `2026101601`。生成时留缓冲区，再用0.5–45 Hz三阶原型 Butterworth 带通、前后向零相位滤波，统一计算全部64通道的共同平均参考，并扣除每通道模拟基线均值。共同平均后空间秩最多63。

静态图与视频对所有词和两种语言使用同一物理比例，**相邻通道基线间隔100 µV**，没有逐语言或逐通道幅度归一化。网页的共同量程控件同时作用于左右条件。语种包络、持续时间、起点、音节／拍数关联及混合差异均为可修改的模型设定，不是真实神经规律；没有拟合这十组词的实测中日效应。另附 [同一过程的两个随机实现](data/null_same_process_two_draws.npz)，用于展示无条件差异时曲线也会不同。

## 文件、单位与精度

- [完整NPZ](data/synthetic_10words_64ch.npz)：`data_uV` 形状为 `(10,2,8,64,1280)`，依次是词、条件、模拟重复、通道、时间；条件顺序为 `zh, ja`。包含全部160段模拟数据、时间、通道、坐标和合成标记。单位为 **µV**。
- [模拟重复索引](data/simulated-trial-index.json)和[模型参数](data/model-parameters.json)保留身份与生成设置。`data/csv/`、`data/edf/` 各20份，只导出每词每条件的**第1次**模拟重复；其余重复在完整NPZ中。
- CSV首列为相对模拟任务起点的秒数。EDF首样本对应相对时间−1秒，因此EDF记录内第1秒才是模拟任务起点；注释和身份字段带有 `SYNTHETIC` 标记。
- EDF采用±128 µV的16位编码，半LSB量化误差上限约 **0.001953155 µV**；它与NPZ浮点值不应要求逐位相等。用于继续计算时优先使用NPZ。

MNE使用伏特作为EEG内部单位，导入 `data_uV` 前必须乘 `1e-6`；不要把微伏数组直接当伏特。显示时再乘 `1e6` 可回到µV。

## 来源与复现

[来源清单](sources.json)区分读音核验、传感器模板、可视化方法和幅度参考。PhysioNet EEGMMIDB是64通道、160 Hz的运动执行／想象数据，不是内言语，本包未复用其波形。MNE教程提供接口与展示方式参考；本包没有使用个体MRI、皮层前向模型或 `SourceSimulator` 来生成解剖源信号。本地T-MSPD样本只用于查看粗略幅度范围，未复制任何实测样点；它不是这十词的模板。

安装 `requirements.txt` 所列Python依赖，并准备 `ffmpeg`、`ffprobe` 和 Noto Sans CJK字体。以下 `SIM_PACKAGE` 指本包，`SIM_OUT` 是新的输出目录；`--root` 本身就是输出包目录：

```bash
SIM_PACKAGE=/absolute/path/to/package
SIM_OUT=/absolute/path/to/rebuilt-package
python -m pip install -r "$SIM_PACKAGE/requirements.txt"
python "$SIM_PACKAGE/tools/generate_data.py" --root "$SIM_OUT" --research "$SIM_PACKAGE/research"
python "$SIM_PACKAGE/tools/render_media.py" --root "$SIM_OUT"
python "$SIM_PACKAGE/tools/build_viewer.py" --package "$SIM_OUT"
```

只重绘静态图可给渲染器增加 `--figures-only`。生成核验记录位于 [verification/generation.json](verification/generation.json)，最终文件和媒体核验以包内实际记录为准。词典摘录继续保留原作者署名与许可；本包的模拟波形不赋予对词典或第三方资料的独占权利。

离线查看器已用Chromium实测切词、70个文件链接、通道筛选、共同量程和游标播放；没有外部网络请求。当前托管浏览器限制file URL，因此自动检查通过localhost载入同一份自包含HTML。普通浏览器可直接打开HTML。可选浏览器审计脚本另需Playwright与Chromium，不影响查看或生成。
