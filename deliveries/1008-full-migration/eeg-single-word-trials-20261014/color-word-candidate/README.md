# 单词级 EEG 实际提取：ds007591 的 10 个 covert 试次

已从真实公开 EDF 提取 5 种词标签各 2 个独立试次，共 10 个窗口。每窗 6.25 秒、256 Hz、128 个 EEG 通道（每通道 1600 点）；另保留 11 个辅助／触发通道的原始编码和物理值。共 2,048,000 个 EEG 数值。

**这份材料尚不满足中文与日语相同文字的对比要求。** 原仓库 `events.json` 写的是 “The word 'green'” 等英文词；未核实实际日语词形。不能自行把 yellow 译成「黄色」后声称实验默念了日语「黄色」，也不能用日本机构所在地代替实验语言证据。

## 文件

- `plots/ten_real_word_trials.png`：10 个试次的 EEG006 真实波形（数据通道元数据标记 good）。
- `extracted/*_eeg-uV.csv`：128 个 EEG 通道的原 EDF 校准电位，单位 µV，附绝对样点、原记录时间和分析窗内时间。
- `extracted/*_lossless.npz`：EEG 的 V 数值、全部 139 个信号通道的原生物理值和原 EDF int16 编码。通道单位逐个存储，TRIGGER 无单位。
- `manifest.json`：事件行、真实触发样点、作者分析窗、单位、源文件／输出 SHA256、处理限制。
- `trial_windows.csv`：10 个窗口的起止时刻与样点清单。
- `verification.json`：独立 EDF 数字校准解析与 MNE 1.11.0 逐点交叉验证结果。
- `source/`：从原库保存的事件／通道／任务说明；交付包省略完整 109,485,866 字节 EDF，原 EDF 已在云端下载并校验。
- `protocol/`：固定作者代码提交后读取的实际提取、尾窗截取和参数配置代码。
- `extract_trials.py` / `plot_trials.py`：可重跑的提取和绘图程序。
- `provenance.json` / `download_source.py`：固定源提交、官方 EDF 下载地址及可重跑的 SHA256 下载验证程序。

需要重跑时，在本目录先运行 `python3 download_source.py`，再运行 `python3 extract_trials.py`。提取依赖 NumPy；绘图另依赖 Matplotlib。本地独立读数校验使用 MNE 1.11.0，不作为提取必需依赖。下载保留正常代理和 TLS 校验。

## 为什么不能直接用事件 onset 向后截 6.25 秒

原 `events.tsv` 的 onset 精确等于 EDF TRIGGER 上升沿。作者的 `extract_epochs_from_trigger` 却从触发沿**之前**取数据：

```python
full_start = (trigger_sample // 8 - 359) * 8
full_stop = full_start + 2880
analysis_start = full_stop - 1600
analysis_stop = full_stop
```

2880 点 / 256 Hz = 11.25 秒；作者 `DatasetUHD.parse_npy_files` 再取末尾 6.25 秒用于 5 次 1.25 秒重复的分析。因此本次遵循作者实际数字代码，没有把 BIDS onset 向后截取当成内言语窗口。`constants.py` 把 2880 点注释为 6.25 秒，与数字不符；这一矛盾已显式记录。

第一个 green 试次：真实触发为 97.625 秒，作者分析窗为 **91.40625–97.65625 秒**，对应从第 23400 个样点到第 25000 个样点之前（0-based、右端不包含）。时间戳是客观实验标记与作者分析规则，不是直接测得的心理默念开始时刻。

每个独立试次只分配了一个词标签，包含 5 次计划重复。没有把 5 个理论 1.25 秒子窗冒充 5 个独立单词试次，也没有推断每次实际内言语的精确起点。

## 单位和验证

CSV 保留 EDF 原生 µV 数值；NPZ 的 EEG V = µV × 1e-6。原库说明 EEG 有 10 倍前置放大增益，本次保留发布文件数值，没有再次除以 10。没有滤波、基线校正、归一化、重参考、重采样或删除坏通道。元数据中的通道状态原样保留；预览选用标记 good 的 EEG006。

完整 EDF SHA256 与 Git annex 原始期望完全一致：

`6636c862212b5fe74bb1c394c3ce899d4bf82764ae86b2f0d084e7ee888864fc`

100 个事件 onset 全部精确匹配实际 TRIGGER 上升沿。10 个导出窗口的 139 个通道（2,224,000 个信号／辅助／触发值）与 MNE 独立读取结果逐点一致到浮点舍入精度，最大信号误差 6.94e-18 V。CSV 使用 17 位精度并通过 Python float 精确回读；NPZ 数字编码和 EEG 数组精确回读。

## 可核查来源

- 数据：<https://openneuro.org/datasets/ds007591>
- 本次固定读取的数据 Git 提交：<https://github.com/OpenNeuroDatasets/ds007591/tree/cf733a064bbd10827611c50647399d3761d2b196>
- 数据 `events.json`：<https://github.com/OpenNeuroDatasets/ds007591/blob/cf733a064bbd10827611c50647399d3761d2b196/events.json>
- 本次固定读取的作者分析代码：<https://github.com/arayabrain/uhd-gmail-public/tree/0d1726f291866d7da34041a89fdd4e01ecf6da63>
- 作者实际触发窗代码：<https://github.com/arayabrain/uhd-gmail-public/blob/0d1726f291866d7da34041a89fdd4e01ecf6da63/uhd_eeg/bids/extract.py>
- 作者尾窗代码：<https://github.com/arayabrain/uhd-gmail-public/blob/0d1726f291866d7da34041a89fdd4e01ecf6da63/uhd_eeg/datasets/DatasetUHD.py>
- 论文：<https://doi.org/10.1101/2024.05.09.591996>

数据说明的 DOI 指向 v1.0.3；本次实际读取的是上面固定的 Git 提交，并以完整 EDF annex SHA256 验证对应物理数据，未把可变 main 冒充不可变发布快照。

以上波形可展示单词试次提取过程。它们不能单独证明词意、语言或文化导致任何 EEG 差异，也尚不能与中文形成合格的相同汉字内言语配对。
