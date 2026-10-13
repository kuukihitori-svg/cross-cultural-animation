# 中日整句内言语 EEG：共同文字标签「学校」

已完成真实波形图与 12 秒 MP4：双方都取内言语／想象发声阶段的前 3 秒。两库的整句标签均包含「学校」。图像与视频没有使用 Hino 的识词 ERP，也没有合成脑电。

## 观看与文件

- `school-inner-speech-comparison.png`：1280×720 对比图。
- `school-inner-speech-comparison.svg`：可编辑矢量图。
- `school-inner-speech-comparison.mp4`：1280×720、30 fps、H.264、yuv420p、无声。1 秒起始停留，9 秒以 1/3 速度扫过 3 秒 EEG，2 秒最终停留。灰色是完整记录，彩色轨迹随游标展开；没有修改信号的采样时刻。
- 两个 CSV：源 EDF 直接校准为 μV 的原始片段。图只显示中文 Cz 与日语 EEG001；CSV 另保留中文 Fz/C3/C4、日语 EEG064/EEG128。
- `comparison-package.zip`：图、视频、CSV、渲染代码、核对记录与 `source-evidence.zip` 的完整交付包。
- `source-evidence.zip`：实际下载的 EDF 头与短字节片段、事件、句子索引等核对材料。仅保存需要的片段，没有下载或声称校验整份大型 EDF。

## 具体记录与时间零点

| 项目 | 中文 | 日语 |
|---|---|---|
| 数据集 | Chisco / OpenNeuro ds005170 | NEMAR on007808 v1.0.0 |
| 记录 | sub-01 / ses-02 / run-08 / 原始 trial 55 | sub-01 / ses-20240326 / listeningcovert / pangolin / run-01 |
| 文字标签 | 我打算回学校 | 現在は地域外の学校へ通っている。成績は? |
| 标签来源 | 原刺激表，官方 FIF metadata/selection 核对 | 数据集提供的 ASR 转写标签 |
| 任务 | 阅读后整句内言语想象 | 听觉提示后的 covert speech |
| 采样率 | 1000 Hz，3000 点 | 1200 Hz，3600 点 |
| 任务起点 | 原始 trigger 65380 在 593.715 秒；按论文／作者实际 epoch 定义 +5 秒 → 598.715 秒 | covert event sample 1940323 / 1200 → 1616.935833333 秒 |
| 原记录截段 | [598.715, 601.715) 秒 | [1616.935833333, 1619.935833333) 秒 |
| 图中电极 | Cz | EEG001：原始自定义编号，没有改称 Cz |
| 采集参考 | 已核材料未明确，未推断 | FCz（run eeg.json） |

对齐的是各自整段内言语任务的开始，不是共同现实时间，也不是「学校」这个词被默念到的时刻。两库都没有该词在内言语中的独立起点；不能把听觉刺激的词级时刻当作想象时刻。

日语标签是 ASR 结果，不是已人工校对的原始刺激文字。前一条 listening 标签也含「学校」，但本交付没有声称已经听证或核实其与 covert 标签的逐词配对。本图满足“两边均为内言语任务、提供标签含同形汉字”的展示条件，**不是两边都只默念同一个词、观看完全相同视觉文字的受控实验**。

## 信号处理与解读

只按 EDF 头的 digital/physical 范围校准，单位 μV。没有新增滤波、去均值／基线、重参考、平滑、归一化、重采样或试次平均。双方在自己的真实采样时间上作图，不把 1000 Hz 与 1200 Hz 伪装成相同采样率。

两幅图纵轴各用自己的原始标尺。日语文件的 EDF 校准量化步长约 11.951 μV，原始波形有较大 DC 偏置、漂移及可能的伪迹。图中幅度差异受到被试、任务、设备、参考、电极与编码条件影响，**不能证明中文／日语或中日文化固有的脑电差异**，也不是语言解码、统计显著性或读心结果。

日本坐标文件虽公开，但使用 Other 坐标系，缺少轴方向与标准 Cz 映射，所以选择事先固定的真实 EEG001 编号。没有挑选形状好看的通道，也没有声称与中文 Cz 解剖同位。

中文原始触发与官方 500 Hz FIF 事件相差 1 ms，符合采样取整。该实际 run 有 150 个原试次、146 个保留 epoch；metadata、selection、原刺激行全部对齐。原论文快照 1.0.1 与 1.1.2 的源文件 git-annex 标识一致；Excel 全文件 hash 已实测。整份 EDF/FIF 未下载，所附 hash 区分指针标识与实际字节片段。

日语起点以公开 events 的 sample 列为依据。导出的 EDF 触发通道在该点附近受其量化条件影响，没有可独立复核的跳变；不声称已从原始触发重新测出这一边沿。任务事件也不等于参与者实际开始在心中发声的精确时刻。

## 重渲染

解压完整交付包，在包含 CSV 和配置的目录运行：

```sh
python -m pip install numpy pandas matplotlib
python render_comparison.py
python render_comparison.py --video
```

视频还需要本机 `ffmpeg`；配置的字体默认是 Noto Sans CJK，可把 `comparison-config.json` 的 `font_path` 改成本机支持中文／日文的字体。CSV 波形数值保持原样。渲染检查会核实采样数、时间步长、有限数值与 [0,3) 秒窗口，结果见 `render-validation.json`。

`independent-data-validation.*` 是从所取原始字节再次解码、核对 CSV 的独立结果。`chinese-extraction.json` / `japanese-extraction.json` 列出源 URL、原始事件、字节范围、校准与 SHA256。`video-validation.json` 是实际 ffprobe 结果。

## 研究与开放来源

- Zhang 等（2024），*Chisco: An EEG-based BCI dataset for decoding of imagined speech*，Scientific Data：[10.1038/s41597-024-04114-1](https://doi.org/10.1038/s41597-024-04114-1)。[数据集 ds005170](https://openneuro.org/datasets/ds005170)；[原论文快照 DOI](https://doi.org/10.18112/openneuro.ds005170.v1.0.1)。
- Sato 等，*EEG-Speech Brain Decoding Dataset*，[NEMAR on007808 v1.0.0 DOI](https://doi.org/10.82901/nemar.on007808.v1.0.0)；[公开数据目录](https://data.nemar.org/on007808/v1.0.0/)。NEMAR 元数据声明 CC0。
- 相关日语数据说明预印本：Sato 等，*A 1000-hour EEG–EMG–audio dataset of Japanese speech production*，[arXiv:2606.01264v1](https://arxiv.org/abs/2606.01264v1)。本次具体时标与通道校准依下载文件核对，没有从论文标题推断。
- [中文原始 EDF](https://s3.amazonaws.com/openneuro.org/ds005170/sub-01/ses-02/eeg/sub-01_ses-02_task-imagine_run-08_eeg.edf)。
- [中文官方 FIF](https://s3.amazonaws.com/openneuro.org/ds005170/derivatives/preprocessed_fif/sub-01/eeg/sub-01_task-imagine_run-08_eeg.fif)；[原刺激表](https://s3.amazonaws.com/openneuro.org/ds005170/textdataset/split_data_8.xlsx)。
- [日语原始 EDF](https://data.nemar.org/on007808/v1.0.0/sub-01/ses-20240326/eeg/sub-01_ses-20240326_task-listeningcovert_acq-pangolin_run-01_eeg.edf)。
- [日语真实事件](https://data.nemar.org/on007808/v1.0.0/sub-01/ses-20240326/eeg/sub-01_ses-20240326_task-listeningcovert_acq-pangolin_run-01_events.tsv)。

原先 OpenNeuro ds007808 的访问拒绝仍只适用于该服务；本次使用 NEMAR 自己的公开目录与实际返回的文件。没有通过私有链接取得数据。旧版含 Hino 识词数据的指南保留为历史，本交付另用真实日语内言语数据。

核对日期：2026-10-14（Australia/Perth）。本轮未改动 1008 影片或既有剪辑工程。
