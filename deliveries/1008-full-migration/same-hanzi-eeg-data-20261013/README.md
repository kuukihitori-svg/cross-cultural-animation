# 两项含共同汉字、可下载波形的 EEG 来源

核验日期：2026-10-13。这是一篇中文论文的数据和一项日语研究数据集；两项均可下载波形，并已核到实际共同文字。它们是两个独立研究，任务不同，不是控制好的中日语言对照实验。

## 中文：Chisco

Zhang 等（2024），*Chisco: An EEG-based BCI dataset for decoding of imagined speech*，Scientific Data。

- [论文全文](https://doi.org/10.1038/s41597-024-04114-1)
- [官方数据入口](https://openneuro.org/datasets/ds005170)
- [作者代码](https://github.com/zhangzihan-is-good/Chisco)
- [一个已验证的EDF脑电文件](https://s3.amazonaws.com/openneuro.org/ds005170/sub-01/ses-01/eeg/sub-01_ses-01_task-imagine_run-01_eeg.edf)，595,530,560字节，约595.5 MB。

论文最初包含3人、125通道EEG，先读整句5秒，随后空屏内言语3.3秒，再休息1.8秒。EDF另含其他信号和标记；目前仓库README还记有新增的2人，引用原论文时区分原3人和后续扩展。原始EDF、预处理FIF/PKL、句子、事件材料可获取。已实际读取EDF头和信号样本，不是只有下载网页。

## 日语：Hino（2022），Mendeley Data V3

*Effects of Orthographic-Semantic Consistency on Event-Related Potentials in Lexical Decision and Relatedness Judgment Tasks*。

- [官方数据入口／DOI](https://data.mendeley.com/datasets/ky7d44ck47/3)
- [实验1脑电波形](https://data.mendeley.com/public-files/datasets/ky7d44ck47/files/8f025104-2cf3-4fe6-9715-4dc9021a81fa/file_downloaded)：EXP1_ERPs.xlsx，1,108,662,974字节，约1.11 GB。
- [实验2脑电波形](https://data.mendeley.com/public-files/datasets/ky7d44ck47/files/0a0651e3-a246-487b-9ff3-9d638c78402f/file_downloaded)：EXP2_ERPs.xlsx，1,109,125,239字节。
- [真实刺激词表](https://data.mendeley.com/public-files/datasets/ky7d44ck47/files/84701d62-5b42-4399-ba72-6ab20b74bd59/file_downloaded)

实验1为词／非词判断，实验2为词对相关性判断。官方分析脚本列出每实验34人。文件是清理后的逐试次事件脑电，不是连续未处理记录，也不是只给N400均值。每个试次含Subject、Trial、Target、Time与19电极数值，实验1为刺激开始前100毫秒到开始后599毫秒，每1毫秒一点，已经剔除超过±100微伏的试次。用HTTP Range实际核了两个大文件，读到了真实ZIP、表头、时间和通道数值；实际ERP字符串表也含下面三个共同词。这里引用的是研究数据集DOI，未确认独立期刊论文DOI。

## 已核实的共同文字

| 汉字 | 中文实际句子 | 日语实际目标词／读音 |
|---|---|---|
| 利息 | 提前取款会损失利息 | 利息／りそく |
| 提出 | 提出建议和想法的机会 | 提出／ていしゅつ |
| 金融 | 我正在学习金融课程 | 金融／きんゆう |

对应的刺激文件、单元格和日语词表行见 [shared-words.csv](shared-words.csv)。匹配按Unicode原字串，不用简繁转换。中文例句来自刺激表A列，不能把B列类别“金融和付款”算作实际显示句子。“完了”的机械子串匹配因中文可能拆成“完＋了”而未纳入。

**重要使用边界：**中文数据记录整个句子的阅读／内言语，没有这些词各自的独立出现时点；日语数据是单词识别／相关性判断，并非内言语。可以分别分析脑电，但不能直接把两个库的差异归因于中文、日语或文化。尚未提取三个共同词的完整波形，也没有开展跨库统计比较。后续定位中文试次应使用作者事件和预处理文件中的文本标签，不能仅凭本表行号推断时刻。

## 文件与下载

[download-links.csv](download-links.csv)列出可下载原始来源文件；[verification.json](verification.json)及两个download JSON记录核验粒度。中国来源元数据标CC0；日语数据标CC BY 4.0，引用原作者与数据DOI。完整大文件保留在作者数据平台，本交付包提供索引与证据，不重复打包GB级脑电。

此前Xiong2020和Jiao2024的公开附件仅词表，原始脑电未核到公开下载，不能拿它们替代以上波形来源。本轮仅整理研究资料，现有电影、字幕和工程没有修改。
