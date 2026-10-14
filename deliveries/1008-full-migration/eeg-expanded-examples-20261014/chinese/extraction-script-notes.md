# 中文 Chisco 原始 EEG 提取说明

本轮保留 10 个事先由句子标签选择的共享词：警察、能力、事故、生活、大学、理解、秘密、原因、感情、呼吸。每组导出整句想象发声任务开始后的半开窗口 `[0,3)` 秒；原始采样率 1000 Hz，每通道 3000 点。CSV 以 `time_s,Fz_uV,Cz_uV,C3_uV,C4_uV` 保存。

## 刺激、保留试次与任务时间

来源为 OpenNeuroDatasets/ds005170 的 `1.0.1` 快照，具体源文件名从实际 Git 树解析，保留不同 run 的真实零填充与 session 路径。原刺激为作者 `textdataset/split_data_*.xlsx`，不是 `textmaps.json` 的全局索引。后者只能证明句子存在，不能推导 EEG 试次。

读取官方 `derivatives/preprocessed_fif/sub-01/eeg/*_task-imagine_*_eeg.fif`；同一 run 另有 `task-read` 文件，不能混用。FIFF 元数据实际是 **3811 元数据块里的 206/string description 标签**，3811 本身不是 metadata 标签。提取脚本仅接受该块中的 description，排除其它用途的 description。元数据、事件与 `selection` 是一致长度的已保留 epoch 列表。

逐一检查所有已保留 epoch 的官方 `Word` 字段都与原 Excel A 列相符：Excel 一行表头，所以 `Excel 行号 = 原 trial 的 selection 零基索引 + 2`。整个保留列表都通过该关系核对，而非仅查目标句。脚本不会把去除后的 epoch 序号当作原始 trial。

官方 FIF 采样率为 500 Hz，imagery epoch 的 first sample 为 2500、last sample 为 4150，说明相对 trial 起点的任务窗为 5–8.3 秒。FIF 只用于核对刺激、选择与时刻；导出的波形直接来自原 EDF，不使用已预处理 FIF 的样本。

## 真实 Trigger 的数字与物理校准

每个源 EDF 的 `Trigger` 头将原始 signed int16 的数字端点 **−32768、+32767** 对应到物理事件值 **65280、65380**。因此不能把原始整数或 uint16 数值直接当成 65280/65380 的事件代码。

实际使用每个 run 自己的 Trigger 头校准：

`physical_code = (native_int16 - digital_min) × (physical_max - physical_min) / (digital_max - digital_min) + physical_min`

在官方事件预测位置附近读取原始触发字节，查找经校准的 **65280→65380** 边沿。要求唯一边沿与官方 500 Hz 事件相差最多一个 1000 Hz 原始样本，记录 0–1 ms 的差异。原始 Trigger 整数、校准后的事件代码、头信息与精确源字节范围均保留。

最终波形起点为真实 native trial 边沿加 **5000 个原始样本，即 5 秒**。这表示整句想象发声任务起点；不是参与者在脑中念到某个目标词的精确瞬间。

## 警察句子的元数据修订

初始候选“别担心，警察会帮忙的”确实出现在原刺激表 run 23、Excel 第 93 行，但官方 imagine FIF 的 retained selection 中没有该试次。该候选未导出，也未作为已通过的样例使用。

保持共享词“警察”和日语对照记录不变，依据已经核实的刺激与官方保留元数据，改为 **“街头骚乱，警察到场”**，run 35、Excel 第 14 行。修订发生在读取该候选的 EEG 波形之前；原因是原试次未被官方保留，不是其波形形状或幅值。完整修订记录在上层 `candidates.json` 的 `selection_revision`。

## 数值与源证据

Fz、Cz、C3、C4 按每个 EDF 自己的信号头分别校准到 μV，没有新增滤波、基线扣除、归一化、重参考、重采样、平均或平滑。源 EDF+C 的每个片段 record 都从真实 timekeeping TAL 核对连续时刻。EDF+D 被拒绝，避免将间断数据当作连续采样。

每个 3 秒片段通过一段完整 EDF record 的 HTTP Range 请求获得，再从同一真实 excerpt 切出四通道与 annotation 字节。完整 record excerpt 包含该时段的其它信号，仅导出固定的四通道 CSV；这不是下载整份 EDF。每组保留完整源 excerpt、各通道字节片段、annotation、事件、校准头和 SHA256。

HTTP 使用继承的代理与 CA，保持 TLS 验证。只接受精确的 206 / Content-Range 与字节计数，单次完整请求墙钟上限 15 秒，不无限重试。原 Excel 为完整文件，独立与快照 annex 指针的文件大小和 MD5/SHA256 比对；大型 EDF/FIF 只取得所需字节，**没有独立验证整份大型源文件的 hash**。

`source-evidence/acquisition-manifest.json` 记录真实 URL、源字节范围、HTTP 响应、源文件大小、每个片段 hash 与 cache。每个 run 的官方标签、selection、事件与原 Excel 实际单元格也保留。`chinese-extraction.json` 是每组的最终索引；完整逐点审计由另一个解码器执行，其最终结果另见独立审计文件。

## 对照解读边界

这些句子含共享词，但不同于孤立同词或控制汉字、假名、拼音呈现的实验。中文任务与日语任务的句子、提示方式、被试、设备、电极和参考条件没有统一。中国记录 Cz 不能与日语自定义 EEG001 声称相同电极。

这些单试次原始曲线可以展示真实数据、任务时间和不同实验条件，不能将幅度或形状差异归因于中文、日语、汉字、表音文字或文化，也不能据此做语言效应统计或读心。中文整句来自原始刺激表；日文原句是作者 ASR 标签，读音注释不是观测到的内言语音频。

来源论文：Zhang 等（2024），*Chisco: An EEG-based BCI dataset for decoding of imagined speech*，Scientific Data，DOI [10.1038/s41597-024-04114-1](https://doi.org/10.1038/s41597-024-04114-1)。数据集：[OpenNeuro ds005170](https://openneuro.org/datasets/ds005170)。
