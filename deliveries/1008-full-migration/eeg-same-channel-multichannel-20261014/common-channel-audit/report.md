# 单词试次的通道同一性审核

结论：当前中文 T-MSPD V4 与颜色词候选 ds007591 均含多通道 EEG，但无法从已公开的通道标签、坐标和作者代码，确认任何一对采集通道是相同国际标准头皮位置。可验证的共同位点列表目前为空。这里的“无法确认”不等于两套阵列在空间上绝无重叠。

本审核只读取原文件、恢复作者公开坐标文件并生成审计表，没有重新命名 EEG 通道，没有近邻映射，没有插值，也没有对 EEG 波形做新处理。颜色词数据的实际日语词形仍未核实，本审核不将其升级为已验证的日语同词数据。

## 当前数据实际是什么通道

| 数据 | 原始 EEG 通道 | 采样率 | 原文件声明的参考 |
| --- | --- | --- | --- |
| 中文 T-MSPD V4 / S01 | 64 个：FP1、FPZ、FP2、AF3、AF4、F7…FZ、FCZ、C3、CZ、C4…O1、OZ、O2、CB2 | 1000 Hz | Cz |
| ds007591 / sub-1 / 20230529 / covert / calibration run-01 | EEG001–EEG128，是阵列编号，尚无标准头皮位点名称 | 256 Hz | `n/a (raw, pre-reference)` |

中文 channels.tsv 有 65 行，最后一行虽被写为 EEG 类型但原名为 TRIGGER；Curry `.dpo` 将其列入 `LABELS_OTHERS`，实际 EEG 是前 64 行。不能将 TRIGGER 计为第 65 个脑电通道。

颜色词原记录另有 DISPLAY、MIC、EOG、EMG 和 TRIGGER，共 139 个采集通道。可用于脑电的只有 EEG001–EEG128。

## 已查证的坐标与映射限制

1. 中文 `.dpo` 有 64 个原始标签和对应的 `SENSORS` 三维毫米坐标。作者论文声明 64 电极采用国际 10–20 放置系统；源 README 中处理流程使用 EEGLAB/BESA 标准位置文件，并可禁用 Curry 原坐标。但公开材料没有给出与 ds007591 坐标系的配准变换。
2. ds007591 `coordsystem.json` 声明坐标系为 `Other`，说明是 g.tec 的 `electrodes_uhd.xml` 中 Subject/Head 坐标，单位毫米。并未定义标准 10–20 位点对应关系。
3. 作者 XML 的 147 个 `Electrode/Label` 全为空。前 128 个 Subject/Head 坐标与 electrodes.tsv 仅有小数舍入差，MNI 坐标为 NaN；未找到 C3、C4、Cz、Fz、FC3 等标准位点标签或 nasion/LPA/RPA 配准标记。
4. 128 个坐标的 x 全为负值，范围约 −82.01 至 −63.03 mm。作者公开 montage 图也展示左侧密集局部阵列。该阵列与中文全头 64 位点并非相同布局。
5. 固定 ds007591 提交的 18 份 electrodes.tsv 全引用同一个 Git blob。数据 README 对后加入参与者明确写道：`Common electrode coordinates are nominal, not participant-specific.` 这些坐标不能当成所有被试逐人实测位置。
6. 两份坐标的单位同为毫米，但坐标系、原点、轴向及配准不同；仅比较数字或取最近点无法证明“相同通道”。本文不进行跨坐标系最近邻计算。

`verified-common-eeg-channels.tsv` 仅有表头，代表**当前无可验证配对**，不能把某个 EEG 编号直接重命名为 C3 等标准位点。

## 数据质量与参考的附加限制

ds007591 该 run 标记以下 11 个 EEG 通道为 `bad`：EEG001、EEG002、EEG003、EEG004、EEG005、EEG007、EEG008、EEG011、EEG015、EEG017、EEG081。若此前波形展示选择 EEG001，必须标明作者将其判为坏道；新的正式展示应保留坏道信息并优先选 `good` 通道。坏道信息不能因为保留原始数值而删除。

中文声明 Cz 参考，颜色词声明原始、参考未定义。即使后来确认了同一标准位点，也需进一步核实／统一参考，才适合定量对比。对两套覆盖区域完全不同的阵列各自做平均参考，不能自动形成相同空间参考。采样率可通过明确的重采样对齐，但重采样不解决位置、参考、任务和语言标签的差异。

## 现在可以安全完成什么

- 继续交付中文多通道试次，保留真正的标准通道名与原始数值。例如固定提取 F3、FZ、F4、FC3、FCZ、FC4、C3、CZ、C4、CP3、CPZ、CP4、P3、PZ、P4、O1、OZ、O2；这属于同一中文数据内部的固定 18 通道集合，不应称为中日共有 18 通道。
- 颜色词候选可单独展示多个作者标记为 good 的 EEG 编号，附公开阵列图及坐标表；不能宣称这些编号与中文 C3/Cz 等一一对应。
- 用户需要严格相同通道的中日单词内言语数据时，需要更换为公开了标准位点标签／可靠映射、真实单词试次时间与实际刺激词形的数据；或者使用同一帽型、同一标准通道集合、同一参考与实验流程采集两种语言。
- 将来若做空间配准或插值，必须写明这是估计的共同空间信号，保留源通道及变换。不能当成原始同位置实测通道。

## 固定来源

- 中文原始 `.dpo`：SciDB 文件 ID `475bbc21285f5178473dfd0ed63750f6`；本地 SHA256 `720e5d5c24524730ca49d55ddd299e49770f6a8870b1147f3881f6a6d277d34f`。原始 V4 下载记录见上级目录 `chinese-single-word/v4-source-downloads.json`。
- 中文论文：[An open dataset of multidimensional signals based on different speech patterns in pragmatic Mandarin](https://doi.org/10.1038/s41597-025-06213-z)。
- ds007591 固定提交：`cf733a064bbd10827611c50647399d3761d2b196`。
- [该 session 的 electrodes.tsv](https://github.com/OpenNeuroDatasets/ds007591/blob/cf733a064bbd10827611c50647399d3761d2b196/sub-1/ses-20230529/eeg/sub-1_ses-20230529_electrodes.tsv)。
- [坐标系说明](https://github.com/OpenNeuroDatasets/ds007591/blob/cf733a064bbd10827611c50647399d3761d2b196/sub-1/ses-20230529/eeg/sub-1_ses-20230529_coordsystem.json)。
- [原始通道及坏道状态](https://github.com/OpenNeuroDatasets/ds007591/blob/cf733a064bbd10827611c50647399d3761d2b196/sub-1/ses-20230529/eeg/sub-1_ses-20230529_task-covert_acq-calibration_run-01_channels.tsv)。
- [数据 README 的 nominal coordinates 说明](https://github.com/OpenNeuroDatasets/ds007591/blob/cf733a064bbd10827611c50647399d3761d2b196/README)。
- 作者代码固定提交：`0d1726f291866d7da34041a89fdd4e01ecf6da63`。
- [作者原始坐标 XML](https://github.com/arayabrain/uhd-gmail-public/blob/0d1726f291866d7da34041a89fdd4e01ecf6da63/bids/electrodes_uhd.xml)。
- [作者公开阵列图](https://github.com/arayabrain/uhd-gmail-public/blob/0d1726f291866d7da34041a89fdd4e01ecf6da63/scripts/figures/assets/montage_colorless.png)。

详细通道表与文件哈希：`chinese-channel-identity.tsv`、`color-word-channel-identity.tsv`、`channel-audit.json`。审核可由 `python3 audit_channels.py` 重跑。
