# 1000组中日文字、读音与语义对照

按用户指定的“1000个不同共享词，每词一组”建立：**1000个不同的完整同形词**，每组有中文拼音、日语假名读音、双方适用词典释义和可回查的原词条。994组有双方来源文本，其中976组均为Tatoeba例句，18组缺侧以原EEG试次标签补充；剩余6组保留词典对照和真实缺侧标记。

**目前166组已取得并独立核验双侧真实EEG，其中163组属于1000词库，3组为另列的词项补充。**正式EEG候选共有372个不同词：中文成功218组、日语成功278组，成功集合不同，所以不能把任一单侧成功数当作双侧对照数。其余下载被云环境代理HTTP503阻断；保留精确原试次和可续传脚本，未制造或替换缺失波形。

## 查看和下载

- [1000词总表CSV](groups-1000.csv)：Excel可以直接打开，UTF-8 BOM。
- [完整对照资料JSON](groups-1000.json)：原词条、读音限制、释义、例句署名和EEG来源。
- [离线检索页面](index.html)：下载研究主包后解压，用浏览器打开。支持词形、拼音、假名、释义搜索和EEG筛选。
- [下载包与SHA清单](downloads/README.md)：主包、原始来源包和EEG分包。
- [独立审计](audit/corpus-audit.json)、[真实提取状态](eeg/chinese-extraction-status.json)、[日语提取状态](eeg/japanese-extraction-status.json)。

目录新增于既有交付分支，原影片、字幕、工程和此前样例保持原文件。此库用于继续跨文化动画、字幕和文字系统研究；没有对旧影片进行自动重渲染。

## 1000的具体计数

汉字以语素和音节为基础，不能把中文概括成纯粹的“表意文字”。拼音是中文注音方案；假名是日语表音书写系统的一部分，日语通常汉字与假名混用。本库并未把两种读音标注自动当作地位相同的阅读刺激；后续实验仍需控制相同词音、词义、视觉复杂度和任务。

两个词典按**完整词条原字形精确相交**，得到17859个不同的2–4字候选，定版筛选1000个。没有进行繁简转换或日本字形归一；每个字形仅一组，多音、多义或多词条不会增加组数。1000组中包含365个在双词典中成立的EEG候选词、14个义差探索词，余词优先取双方有真实文本例句的常用词。例句可由多个词组引用，1000是词数，不是1000对独立句子或1000名被试。

中文原词条保留繁体、简体及匹配角色；994词至少有简体或繁简同字的中文词条，另6词仅匹配繁体原词条。日语读音保留JMdict与词形相容的reading限制，不用自动翻译或推测读音填空。词典英文释义原文保留，尚未全部转写为中文释义。

“同形”不自动等于“同义”。例如“先生”“丈夫”“手紙”“勉強”适合比较读音、意义和语用；有些看似异义的词仍有部分义项重叠。所有组均明确保留语义待审状态，不能把候选旗标当作已完成的语言学分类。选词、释义和来源详见[词典说明](lexicon/README.md)、[署名和许可](lexicon/LICENSE-ATTRIBUTION.txt)；[14个探索词释义表](lexicon/meaning-difference-exploration.csv)便于后续审阅。

## 真实例句

Tatoeba官方2026-10-10中文、日语详细导出分别有89179和248924句。本轮仅选择有署名字段、句长符合固定规则且由jieba/Sudachi完整分词匹配的原句；保存句ID、当前句子所有者、原始行、日期、字边界和CC BY 2.0 FR链接。当前所有者并不保证等于最早原作者，未重建修改历史。

两句话只分别包含目标词，**不声称互为翻译**，也未逐句审查表达质量。18组以Chisco原句或NEMAR作者ASR文本补齐缺侧，界面显示来源类型；日语ASR未人工听音复核。剩6组缺侧保持空值，不写自造句。参见[例句说明](text-examples/README.md)和[原始文本及边界核验](audit/corpus-audit.json)。

## EEG来源与范围

已盘点Chisco ds005170 v1.0.1全部45个sub-01想象言语run：6681原试次中6243 retained，438不在官方保留选择中而排除；6140个不同完整句。每个保留Word逐项与真实Excel A行及FIF原选择、事件核对。NEMAR on007808 v1.0.0固定Git提交`2e4306dfa3e742ad5201c993e041af86a6468130`：199个sub-01/Pangolin listeningcovert录制，共20515个真实covert试次、66个session；同任务其余被试没有可扩展的covert记录。

严格完整汉字词分词C模式有375个不同词交集。预设保守排除“先生”“丈夫”后373词，每侧试次只使用一次，最大372对。合并ABC字典分词敏感性上限为391词，保守试次唯一可配387对，仍不够1000。重复词能得到1066试次对照，但未用于满足1000词目标。正式固定C模式372；词形、整句边界、身份序列和预声明选择见[配对说明](catalog/pairing/README.md)。

中文取真实校准Trigger 65280→65380边沿，核对官方500Hz事件对应native时点±1点；边沿后5000点开始，提取[0,3)秒、1000Hz、3000点，保存Fz/Cz/C3/C4。日语严格使用原events.sample，提取[0,3)秒、1200Hz、3600点，保存全部128通道原int16及EEG001/064/128物理值CSV。均保留完整EDF记录片段、独立通道数字—物理校准、Range响应、TAL时间连续性和SHA。整个大EDF/FIF未完整下载，其全文件hash没有独立复算。

图固定显示中文Cz与日本EEG001，保留全部native样点和各自纵轴，不增加滤波、去基线、平均、归一化、重参考或重采样。不同任务、非配对被试、整句、设备、电极和参考不能构成受控跨语言实验；对齐的是各自任务起点，不是词出现时刻。原始信号可能有很大直流偏移和伪迹，不称已清洗数据，也不作显著性或文字系统效应结论。

7个EEG候选词没有双方完整词典条目（一杯、一段、山中、最低、最大、水中、街角），在[独立补充清单](eeg-supplementary-cases.json)保留，未硬塞入1000词库。实际完成数以`corpus-summary.json`及各侧提取状态为准。

## 文献衔接

此前已经核验的受控文字系统／音韵ERP研究继续保留在相邻交付目录：[Tan 2025、Horie 2012、Okano 2013、Wang 2017、Li 2025的来源与数据层级](../eeg-expanded-examples-20261014/literature/README.md)。其中Tan E03公开条件平均数据有一个重复发布文件，只确认三种独立条件；不得将论文词例或条件均值伪装成本轮1000词的逐词EEG。

本轮新资料来源：

| 来源 | 用途 | 原始许可／引用 |
| --- | --- | --- |
| [CC-CEDICT / MDBG](https://www.mdbg.net/chinese/dictionary?page=cedict) | 中文完整词形、拼音、释义 | CC BY-SA 4.0；保留原始行和许可原文 |
| [JMdict / EDRDG](https://www.edrdg.org/jmdict/edict_doc.html) | 日本词形、假名、义项及限制 | CC BY-SA 4.0；Electronic Dictionary Research and Development Group |
| [Tatoeba详细导出](https://tatoeba.org/en/downloads) | 中文、日语真实句子 | CC BY 2.0 FR；逐句保留所有者和链接 |
| [Chisco](https://doi.org/10.1038/s41597-024-04114-1) | 中文想象言语EEG | ds005170 v1.0.1，CC0，DOI 10.18112/openneuro.ds005170.v1.0.1 |
| [NEMAR](https://doi.org/10.82901/nemar.on007808) | 日本covert EEG | on007808 v1.0.0，CC0；论文关联以原dataset_description为准 |

## 复现与继续

脚本在`scripts/`，依赖固定版本见`requirements.txt`。只读校验：`python scripts/audit_corpus.py`；重建页面：`python scripts/build_portal.py`；重绘已取齐数据：`python scripts/render_eeg.py --workers 3`。源码不依赖上一轮工作目录。

网络恢复后，中文以`python scripts/extract_chinese_batch.py --fetch --workers 1 --resume-failed`续传，日语以`python scripts/extract_japanese_batch.py --download --workers 1`续传。先核验现有文件并复用缓存，保持原case和试次，不按波形挑选替代案例。全部372取齐后才可用`python scripts/audit_corpus.py --complete`核定完整EEG子集。当前下载故障证据已保存；词库和真实文本资料已完成，EEG采集状态如上明确记录。
