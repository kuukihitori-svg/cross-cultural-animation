# 完整试次标签独立审核

审核日期：2026-10-14。范围：既有 Chisco 中文句子库及 JapanEEG 日语 listeningcovert 库；补查 COFETT 与 Koizumi 2018 元数据。此审核没有把句子重标为单词，没有截取推算的句中时间，没有提取或修改 EEG 样本。

## 结论

既有句子库未找到可以同时满足“独立单词试次、真实事件边界、中日可对应词、两边均为内言语”的配对。它们可以继续作为整句默念示例，但不能用于本次单词提取成果。

日语库完整 20,515 条 covert 事件中，去掉 Unicode 标点及空白、做 NFKC 后，完整标签等于 T-MSPD 任一单字目标的数量均为 **0**：我、你、吃、喝、好、不、冷、热、左、右。左、右分别在 30、41 条较长 ASR 标签中出现，这是句中出现次数，不能转为单词时间。进一步对私、あなた、君、食べる、飲む、良い、いい、否、冷たい、寒い、暑い、熱い、ひだり、みぎ的完整标签匹配也为 0。

**V4 实际词表补核**：中文队取得 V4 原始任务文件后，确认其词表为要、吃、喝、好、不、痛、帮、冷、热、医。针对这 10 个实际目标重新核完整日语标签，匹配仍全部为 0。补查日语独词形式痛い、医者、要る、欲しい、よい、助ける、助けて、否定、不要、医師、痛み、好む、嫌，连同食べる、飲む、冷たい、熱い、寒い、暑い、いい、良い，匹配均为 0。因此没有可进入后续原声刺激验证的完整标签候选。具体计数见 `v4-actual-word-full-label-search.json`。

## 中文完整标签

- 从仓库提交 `716994d3bfdb4b3a687c3b3afc8a79e85c5c9323` 的 `eeg-catalogue-and-headers.zip` 取得 canonical metadata；45 个 run 共 6,243 条保留试次。目录内保留原始 run、原始 trial 和 Excel 行号，未将子词变成试次。
- 再核 45 份原始刺激表的全部 6,681 行，包含官方剔除的 438 行。最短标签都是 4 字，只有 9 条：声音小点、好久不见、晚会愉快、您在哪里、可以辞职、当然可以、差不多了、你还好吗、生日快乐。它们是短句或固定表达，不能直接当成单个实验词。
- 6,243 条完整标签对 CC-CEDICT 的 121,500 个简体 headword 精确查找，仅命中 5 条：好久不见、生日快乐、机不可失，时不再来、物以类聚，人以群分、生命在于运动。字典允许收录短语、谚语；这 5 条不构成独立单词实验的证据。
- 两个 canonical 库的**完整原始标签**字面交集为 0。这里只陈述字面检查，不把它扩大为“所有跨语言词义都无法对应”。

[Chisco 原论文](https://www.nature.com/articles/s41597-024-04114-1)明确任务为先读文本，再想象说出它，试次含 5 秒阅读和 3.3 秒 imagined speech；这提供整段默念阶段，不提供句中每个词的时间。

## 日语完整标签与时间证据

原日语 canonical 库共 20,515 条 covert 事件，与[作者 2026 数据论文](https://arxiv.org/html/2606.01264v1) Table 4 中 covert 计数一致。论文原文：

> “The entire 5-second mental repetition period was defined as a single covert speech event.”

参与者听 5 秒自己的先前有声录音，随后在 5 秒窗口内默念它。论文图中的红色 word boundaries 是有声波形的标注，不能继承为默念时间。

目录中确有 447 条不超过 4 字符的短 ASR 标签，例如「共産主義」「携帯電話」「放射線」。短 ASR 标签不证明整段 5 秒提示及内言语任务只包含那个词：须核原声刺激、转写完整性及任务说明，不能自动登记为单词试次。本次与可取得中文目标对应的完整标签没有命中。

日语数据原始版本和任务说明：[NEMAR README](https://data.nemar.org/on007808/v1.0.0/README.md)，对应 OpenNeuro `ds007808`。canonical 记录保留 `label_is_asr: true`、`asr_label_verified_by_listening: false`。

## 其他来源复核

**COFETT / ds006317**：[作者 master README](https://github.com/baoyudu/COFETT/blob/master/README.md)写明阅读阶段每词 0.4 秒高亮，随后默念**整句**，时长 `0.4(x+1)` 秒。阅读的词高亮时间不能当成默念的实际词时间。此来源未作为独立单词任务使用。

**Koizumi 2018**：[DOI 10.1109/EMBC.2018.8512520](https://doi.org/10.1109/EMBC.2018.8512520)，题目为 *Development of a Cognitive Brain-Machine Interface Based on a Visual Imagery Method*。PubMed PMID 30440574 和 OpenAlex 摘要确认研究包含 internal pronunciation of words without emitting sounds。OpenAlex 返回非开放全文、无 repository fulltext；Europe PMC 无 supplement，无公开原始数据 accession；GitHub 以作者+EEG+imagined 的仓库检索无结果。IEEE 页面仅返回 202 空响应，东京大学仓库请求 502。

本次未取得原文里的完整单词刺激表，也未找到实际 EEG 原始文件与事件表。因此它仍只是文献候选，不能据二手文献的方向词名单提取或宣称已取得日语「左／右」数据。这些检查不足以证明数据永久不公开，只表示目前没有核验到可下载文件。

## 本地证据与复现

- `audit_complete_labels.py`：只读完整标签与词典，输出 `complete-label-audit-summary.json`。
- `zip-catalog_chinese-trials.json`、`zip-catalog_japanese-trials.json`：从既有 GitHub 交付 ZIP 原样取得的 canonical 标签。
- `all-6681-original-stimuli-dictionary-check.json`：原始刺激全表审核，含剔除试次检查。
- `t-mspd-target-full-label-search.json`：10 个中文目标完整标签匹配，不作子串定位。
- `v4-actual-word-full-label-search.json`：V4 实际中文词表及日语完整词形候选匹配。
- `fetch-*.json` 与 `*.body`：公开来源实际 HTTP 状态和响应；429、404、502、202 空响应均如实保留，没有绕过访问限制。

独立检查命令：`python3 audit_complete_labels.py`。运行通过，未修改仓库或环境草稿，未上传、未联系作者。
