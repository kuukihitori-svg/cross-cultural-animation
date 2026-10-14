# 中日同形词真实文本例句

这里保存真实公开文本，配合定版的 **1,000 个不同同形词**词库。没有使用模型生成句子，也没有把同一句中的不同字串伪装成新的 EEG 试次。

- 976 个词在 Tatoeba 中文、日文详细导出中都有符合完整词边界的句子。
- 18 个 EEG 词的 Tatoeba 一侧缺句，补引现有 Chisco 刺激原文或日本 EEG 事件表的 ASR 标签，明确标为 `source_type=EEG_trial_label`。
- 共 994 个不同词有双方来源原文。人間、勉強、手紙、放心、皮肉、結束的部分或全部句例缺失，保留为字典层面的对照；没有编造补句。
- 文本组按不同词项计数。一个原始句子可以支持多个不同词项；这些组不代表 1,000 次独立实验或已控制变量的中日 EEG 对照。

## 文件

`selected-examples.json` 和 `selected-examples.csv` 是供统一索引使用的 1,000 词文件，包括缺侧字段和 EEG 标签补例。每词有 `group_id`，中文和日文对象保留文本、句 ID、署名、来源 URL、来源类型、许可和 ASR 标记。`coverage` 表示所有来源合并后的覆盖；`tatoeba_coverage` 单独表示 Tatoeba 覆盖。

`selected-1000-examples.json` 和同名 CSV 只含 Tatoeba 例句，没有 EEG 标签补例：976 双侧、13 仅中文、10 仅日文、1 双侧缺失。它们引用 944 个不同中文句 ID 和 912 个不同日文句 ID。

`shared-token-example-pairs.json` 和同名 CSV 保存更大的候选池：1,858 个双词典同形词，各有两侧完整词句例，来自 1,725 个不同中文句 ID 和 1,710 个不同日文句 ID。`both-sentence-wordlist.txt` 是对应词表。

`chinese-token-examples.json`、`japanese-token-examples.json` 是完整分词例句索引。`source/` 保留官方压缩包、下载信息、来源 SHA256、Tatoeba 许可网页原文，以及已核取得的 Chisco 许可原文。日本数据许可见 `../catalog/japanese-sources/dataset_description.json`。

## 选择和边界

Tatoeba 官方 2026-10-10 导出包含中文 89,179 句、日文 248,924 句。仅选择具有具体当前所有者用户名、长度 6–160 字符的句子。中文使用 jieba 0.42.1，`HMM=False`；日文使用 SudachiPy 0.7.0 / SudachiDict-core 20260723.1，`SplitMode.C` 的最长词。只接收 2–4 个汉字组成的完整 token，保留原始字形，不做简繁转换或日语词形归一化。每词优先采用满足这些条件的最小数字句 ID。

原始句、压缩包行号、日期、匹配 token 的字符起止位置和所有分词表面形式均保留。EEG 补例使用已经核验的试次标签和词边界，不据此推定单词在脑电中的具体起点。

## 许可和解释

Tatoeba 官方下载页明确详细文本导出采用 **CC BY 2.0 FR**，部分句子还可以采用 CC0；这里统一保守保留 CC BY 2.0 FR、来源链接与详细导出提供的用户名。用户名字段表示当前句子所有者，不表示我们已经重建全部原始作者及编辑历史。原文未改写。再发布时应保留每句的来源链接、署名字段与许可链接，不只引用本索引。

- 下载及许可说明：https://tatoeba.org/en/downloads
- 使用条款：https://tatoeba.org/en/terms_of_use
- 文本许可：https://creativecommons.org/licenses/by/2.0/fr/
- Chisco 和日本 EEG 数据的 `dataset_description.json` 均声明 CC0；保留对应数据集引用。日本补例是作者提供的 ASR 文本，未经听音复核，可能存在识别错误或不自然表达。

两侧例句是分别查得的真实用例，**未核实为互译句**，也未逐项核实同义、语法正确性或实验刺激适用性。同形词可能存在不同含义，14 个指定探索词尤其需要逐义核查。文件中的 `translation_pair_verified`、`meaning_equivalence_reviewed` 均为 `false`。

## 复现

在项目根目录配置 `deps/` 中声明版本的 jieba、SudachiPy 和 SudachiDict-core 后运行：

```bash
python scripts/build_text_examples.py \
  --candidate-file lexicon/all-exact-matches.json \
  --selected-file lexicon/selected-1000.json \
  --eeg-cases-file catalog/pairing/cases.json
```

已保存分词索引时，可以增加 `--reuse-index`，避免重复分词。来源压缩包保存 SHA256；原始行和词边界另外接受 `scripts/audit_corpus.py` 的独立核验。
