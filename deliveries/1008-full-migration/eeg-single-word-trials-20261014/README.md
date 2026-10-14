# 单词级内言语 EEG：真实试次切片

本轮实际提取了 **中文10类、每类3次，共30段原始EEG**，另保留 **5个颜色词各2次、共10个covert候选试次**。数据与图均已校验。

**中日相同文字的单词试次配对尚未完成。** 颜色词库公开的是英文单词 green、magenta、orange、violet、yellow，没有核实的日语词形；不能自行翻译后把它与中文对应。本交付不会把整句片段叫成单词。

## 查看与下载

- 中文波形总图：[chinese-ten-classes.png](review/chinese-ten-classes.png)。每类展示首个真实试次，完整包各有3次。
- 颜色词候选总图：[ten_real_word_trials.png](color-word-candidate/plots/ten_real_word_trials.png)。原英文标签保留，未称为日语文字对照。
- 中文Excel可读CSV：`chinese-single-word/extracted/`，每个文件包含FZ/C3/C4、原文件时间及原采样点编号。
- 中文全部64通道：[TMPSD_V4_S01_30_single_word_trials_raw.npz](chinese-single-word/extracted/TMPSD_V4_S01_30_single_word_trials_raw.npz)，`data_uV.shape=(30,64,1000)`。
- 颜色词128通道CSV和原数字/物理值NPZ：`color-word-candidate/extracted/`。
- 整理好的下载包：[single-word-eeg-package.zip](single-word-eeg-package.zip)。图已直接放入对话，文件下载使用GitHub。
- 精确范围与单位：两边各自的manifest、`PAIRING_STATUS.json`、`file-checksums.json`。

## 中文数据：官方公开V4

来源为[T-MSPD SciDB数据记录](https://doi.org/10.57760/sciencedb.24416)的公开V4，许可CC BY 4.0，相关论文DOI [10.1038/s41597-025-06213-z](https://doi.org/10.1038/s41597-025-06213-z)。已保留官方版本公开状态与许可元数据；没有访问V7受限文件。

实际V4刺激图为“要、吃、喝、好、不、痛、帮、冷、热、医”，与新版论文表中的“我、你、吃、喝、好、不、冷、热、左、右”不同。原始数码TTL类别是可靠标签；词名依据公开V4刺激图、`imaginedspeech.m`的`dir('*.png')`及索引逻辑复原，明确标为 **code-derived**。没有作者实际运行的图片顺序日志，不能把推导升级为已核实的原始逐词日志。

按程序的字典序复原：TTL1=要、2=医、3=吃、4=喝、5=好、6=不、7=痛、8=帮、9=冷、10=热。原文件名、字典序和文字依据均在中文manifest中保留。每类选最早3个有效试次，未按波形挑选。

每段取原始Curry真实触发沿开始的 `[0,1)` 秒，1000 Hz、1000个样点、64 EEG通道；指令图明确提示出现后进行Imagined Speech。提示的视觉处理也包含在该窗内，触发沿不等于脑中开始默念的精确时刻。

### 事件导出误差

原Curry TRIGGER、CEO与BIDS事件时标相同；GDF导出事件表的POS按1基解释后比真触发沿早1毫秒。另GDF含256字节额外header，标准MNE1.11不能直接解析。正式数据取自原Curry精确HTTP206片段，而不是这个量化及事件偏移的GDF导出。

每段保留触发前8点及完整1000点的65通道原始二进制，已独立复读核验30个触发沿、1,920,000个EEG数值和CSV。原Curry完整文件未下载，其官方MD5只作为源身份；实际取得的每个片段SHA256均已复算。没有把片段校验当作整文件校验。

## 颜色词候选来源

来源[OpenNeuro ds007591](https://doi.org/10.18112/openneuro.ds007591.v1.0.3)，CC0；固定数据与作者代码commit、原EDF完整SHA256均保留。实际下载109,485,866字节原EDF，原EDF文件不重复附入小包。

每段是6.25秒、256 Hz、1600样点、128 EEG通道，任务covert，每段计划重复同一词5次。作者提取代码使用触发前11.25秒epoch的末1600点；因此不能直接把BIDS onset至onset+6.25秒当作默念窗口。例：green首次作者分析窗91.40625–97.65625秒，原触发沿97.625秒。该源代码时长注释有2880点=6.25秒的错误，实际2880/256=11.25秒；跟随已记录的数值代码。没有把五个计划重复伪装为五个有独立心理时标的试次。

10个窗口全部139信号通道已用独立MNE读取器交叉检查，2,048,000个EEG值与原数字/物理校准对应。CSV保留原EDF微伏值和直流偏置，未额外除以10倍前置放大增益。源bad-channel标记保留；图使用原库标为good的EEG006。

## 复现

Python 3.12；依赖版本见`requirements.txt`。先安装所需库，Matplotlib缓存需设到可写目录。包内已有全部提取结果和原片段，可离线验证中文：

```bash
python review/audit_chinese_native.py
python review/plot_chinese_native.py
```

中文源重提取：`python chinese-single-word/extract_curry_single_words.py`，使用公开版本精确Range。颜色词先执行`python color-word-candidate/download_source.py`下载并校验原EDF，再执行其`extract_trials.py`；所有请求保留TLS验证和平台配置的代理。

未追加滤波、去基线、归一化、平均、重采样或伪迹剔除。图保留直流偏移；原始波形不能直接用于证明中文与日语的差异。数据包中包含所有来源、许可、样点与标签限制。

## 尚待完成

旧Chisco完整6681原刺激（6243保留试次）未发现可验证的独立词刺激；NEMAR 20515完整covert标签没有本轮中文目标的独词配对。COFETT阅读阶段的逐词高亮时间也不能转移到整句默念阶段。对应研究计数在`pairing-research/`。

要完成用户要求的中日同词对照，仍需取得有实际日语词形、独立单词默念任务与真实事件文件的可下载原始数据，或补采对应实验。当前文件可作为已提取的原始单词试次材料继续使用，配对状态保持未完成。
