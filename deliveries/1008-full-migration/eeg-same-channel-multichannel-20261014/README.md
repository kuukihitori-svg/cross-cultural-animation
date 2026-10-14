# 相同通道的多通道原始 EEG

本包把中文30个独词想象试次导出为 **相同64个通道、相同列顺序** 的CSV，并保留全部64通道NPZ。每段1秒、1000Hz、1000个原始样点；所有1,920,000个电位值精确回读一致。可以用Excel查看每个CSV。

**这是中文同一受试者多个试次的相同通道数据；尚未得到中日两库相同电极位置的多通道对照。** 颜色词源EEG001–128为左侧密集阵列，沒有已验证的C3/Cz/Fz等对应表。中文声明Cz参考，颜色库声明原始未参考，不能通过重命名或最近邻替代真正同通道。

## 直接使用

- `csv64/`：30个CSV，每个文件的64电极列完全一致，外加相对时间、源时间、原始采样点3列。列名保留原大写FZ/CZ/PZ/OZ。
- `channel-order.csv`：完整64通道名、索引和展示名称；FZ→Fz等只改展示大小写，不改变电极或数据。
- `TMPSD_V4_S01_30_single_word_trials_raw.npz`：`data_uV.shape=(30,64,1000)`，float32原微伏；`data_V`为换算到伏的数据，`channel_names`、样点和数字类别都在文件里。
- `same-eight-channels.png`：两个中文真实试次的相同F3、Fz、F4、C3、Cz、C4、Pz、Oz八个通道。该图已直接显示在对话；下载无需聊天文件链接。
- `manifest.json`：每段真实触发时间与标签复原依据；`common-channel-audit/`记录跨库通道及参考核查。

原始中文64电极：FP1、FPZ、FP2、AF3、AF4、F7、F5、F3、F1、FZ、F2、F4、F6、F8、FT7、FC5、FC3、FC1、FCZ、FC2、FC4、FC6、FT8、T7、C5、C3、C1、CZ、C2、C4、C6、T8、M1、TP7、CP5、CP3、CP1、CPZ、CP2、CP4、CP6、TP8、M2、P7、P5、P3、P1、PZ、P2、P4、P6、P8、PO7、PO5、PO3、POZ、PO4、PO6、PO8、CB1、O1、OZ、O2、CB2。TRIGGER是定位信号，未混入这64个EEG列。

## 来源与限制

T-MSPD SciDB24416公开V4，CC BY4.0；数据记录DOI10.57760/sciencedb.24416，相关论文DOI10.1038/s41597-025-06213-z。V4刺激图为要、吃、喝、好、不、痛、帮、冷、热、医。词名由公开图片与MATLAB程序文件字典序复原，尚缺作者实际运行词序日志；可靠数字事件类别与推导词名分开保存。

原采集Curry触发沿和样点已经逐段核实。事件是提示起点，未测得精确心理起点。原始数据包含直流偏置，未加滤波、去基线、归一化、重参考、插值或重采样。

前轮完整原始片段、许可元数据和复现来源仍在相邻[单词试次交付](../eeg-single-word-trials-20261014/README.md)。本包主要补齐64列CSV，不重复全部源片段。标准通道名相同不自动解决不同参考、不同被试或不同词语任务的实验差异。

## 校验

`python verify_exports.py`验证每个CSV与NPZ的全部样点和列顺序；`python common-channel-audit/audit_channels.py`从包内固定来源快照核验电极信息。几何审核只报告可核实的身份，不对不同坐标系做配准、近邻替代或插值。全文件SHA见`file-checksums.json`。
