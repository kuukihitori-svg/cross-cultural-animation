# JapanEEG 学校内言语试次：独立单位、通道与时间审计

日期：2026-10-14（Australia/Perth）。只读元数据及现有提取清单；额外只读取真实 electrodes.tsv 4109 字节、coordsystem.json 242 字节。未重复下载 EEG。

## 结论

**可以展示相对于内言语任务起点的同期 EEG，但需使用真实通道名，不把 g.Pangolin 通道改叫 Cz，也不能称波形片段为“想学校这个词的特定瞬间”。** 两库使用不同句子、被试、设备与通道；该图是任务阶段并排展示。

## 单位与原始校准

依据：
- `japan-access/nemar/school-edf-header-parsed.json`：EEG001…EEG128 physical dimension 为 `uV`。
- `japan-access/nemar/school-channels.response`：EEG 通道单位 `µV`。
- `school-eeg-json.response`：1200 Hz，EEGReference `FCz`，Ground `AFz`。

EDF 数字→物理转换：
`uV = (digital - (-32767)) × (428854.1 - (-354350)) / (32767 - (-32767)) - 354350`
等价：`uV = digital × 11.951110873744925 + 37252.05`。

**native EDF 物理单位是 µV，不是 V。** 直接解码并校准结果不要再乘 1e6。若使用 MNE `get_data()`，MNE 通常返回 SI V，此时乘1e6回到µV；必须明确代码路径，不能混合两种单位体系。没有据文件元数据加入另一层未经证实的仪器 gain。

该文件数字到物理量的步长约 11.951 µV，原始幅度有 DC 偏置与较大变化。它是文件的真实编码性质，应保留 provenance；展示可以一致滤波/去均值并说明，不宜把跨库幅度差异归因为中文与日语差别。

EDF 含 141 stored signals：140 实际存储信号 + 1 `EDF Annotations`。BIDS TotalChannelCount=140 与此不冲突。EEG001…128 是128个 EEG，其后还有音频监测、眼电、肌电、触发等，不能全当EEG。

## 通道位置

README 确实说 g.Pangolin 提供坐标。此前带 `acq-pangolin` 的猜测文件路径 404；真实目录清单给出的文件是：
- https://data.nemar.org/on007808/v1.0.0/sub-01/ses-20240326/eeg/sub-01_ses-20240326_electrodes.tsv
- https://data.nemar.org/on007808/v1.0.0/sub-01/ses-20240326/eeg/sub-01_ses-20240326_coordsystem.json

两文件均实际 HTTP200。副本为本目录 `school-electrodes-valid.response`、`school-coordsystem-valid.response`。

coordsystem：
- `EEGCoordinateSystem: Other`
- `EEGCoordinateUnits: mm`
- `Subject head coordinate system from g.tec electrode digitization (electrodes_uhd.xml). 3D coordinates in the subject's head space.`

有128个通道三维坐标，但**没有坐标轴方向/零点/配准矩阵/鼻根及耳点等 fiducial 的说明，没有 Cz 坐标，也没有通道到标准10–20位置的明确映射**。论文只说放电极前测量 Cz、使用高密度网格的128通道子集，不能据此认定某个 EEGxxx 就是 Cz。

这组点 x在 -82.0106…-63.0329 mm，y在 -57.0271…55.9147，z在 -57.0317…50.0463。仅按最大z或距(0,0,z)最近点，不能产生经过验证的中央头顶对应；`Other` 缺乏axis约定时，最大z也不能直接叫“最顶部电极”。建议按预先选定的真实编号展示 EEG001（或几个等间隔编号），标为 g.Pangolin 原始编号、自定义左侧高密度子集，参考 FCz。不赋予未经证实的标准电极或皮层区域标签。

固定编号是展示选择，不是解剖匹配。无法确认Cz并不阻止相同任务相对时间轴的波形展示。

## 学校试次的时间

`ses-20240326_run-01_events.response` 真正 covert 行：
- sample=1940323
- onset=1616.9358 秒
- duration=5.0000 秒
- wav_onset=n/a
- value=`現在は地域外の学校へ通っている。成績は?`

`covert-events-json.response` 定义：covert onset直接来自1200Hz的触发sample；value为 ASR transcript。

精确起点：1940323 / 1200 = **1616.9358333333332 秒**。TSV 四舍五入差33.3微秒，远小于一个采样间隔0.8333ms；直接 sample 锁0最稳妥。共同0…3秒窗有3600个日语样本；如取3.3秒则3960个样本，都位于5秒covert阶段。

`japanese-school-extraction-manifest.json` 另验证 EDF+C 记录1616–1619的 TAL 时间连续。不存在把不连续记录按普通连续文件错误截取的证据。

**它是整个内言语阶段的起点，不是学校一词的起点。** 学校存在于对应完整句子的 ASR 文本；不能从源文本的字序推定脑中各词发生时刻，也不能把 preceding listening 的词级音频对齐转成 covert 各词的脑活动时刻。素材并非屏幕呈现相同汉字词，所以最准确描述是“含‘学校’的中日句子内言语任务；按任务起点对齐”。

## 建议图注

“中文／日语：含‘学校’的句子内言语。0秒＝各数据集内言语任务阶段起点；显示0–3秒。通道为各库真实标签，未作解剖同位匹配。波形来自不同参与者、设备和句子，仅供任务阶段展示。”

原始显示注明µV和FCz；若后续统一滤波、去均值、标准化或重采样，逐项明示且附可还原原始数值，不把标准化曲线继续标为µV。两条波形不能证明国别/语言固有差异，不能作实验匹配后的显著性结论。
