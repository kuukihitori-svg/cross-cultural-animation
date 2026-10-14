# 中日完整词形对照词库：1000 个不同共享字形词

本表从 CC-CEDICT 与 JMdict_e 的完整词条精确相交中选取 1000 个不同词形。两个原始词典有 **17859** 个符合条件的共同词形（2–4 个 CJK 汉字）。每个词形只占一组；未拆分复合词，未进行繁简转换、日本新旧字体转换或 Unicode 归一化替换。

这属于**词典资料对照**。每组保留中文原始数字声调拼音、日文原始假名读音，以及双方各自的英文释义。相同字形可能存在异义或多义：没有进行逐词人工语义核查，`semantic_review_status` 明确标为 `not_manually_reviewed_orthographic_match_only`。读音为词典标注；没有据此声称存在对应 EEG，`eeg_evidence_status` 标为 `dictionary_record_no_eeg_claim`。后续实际脑电证据需另行关联。

中文每项明确标出 `traditional`、`simplified` 或 `traditional_and_simplified_identical`，不把转换后的字当作原始共享字形。日语读音遵守 JMdict 的词形限制（`re_restr`），释义遵守 `stagk` / `stagr` 限制，并保留义项编号。JMdict 未重复写出的词性按该词条前一义项继承，同时保留是否原文显式给出的标记。

`selected-1000.csv` 为 Excel 可读 UTF-8 BOM 表；`selected-1000.json` 包含完整结构化证据；`all-exact-matches.*` 保留所有候选。`summary.json` 给出实际容量、筛选规则、不同字数及字形统计。原始压缩词典、下载来源、哈希和许可页面在 `sources/`。CC-CEDICT 用解压后行号定位；JMdict 用 `ent_seq` 词条 ID 与义项编号定位。

筛选优先采用 JMdict 原始常用标记和新闻频次档位；这些只代表日语词典的优先级信息，没有推断中文频率，也没有作跨语言常用度测量。若提供 `--required-file`，这些已核实存在于两个词典的完整词形必须进入表；若提供 `--prefer-file`，其余词优先从该表选取，再按固定词典优先级排序。命令的参数与词表应随结果保存。构建可复现：`python scripts/build_lexicon.py`；需固定此处保存的源文件版本，在线最新版本可能变化。

词典资料及派生表采用 CC BY-SA 4.0；详见 `LICENSE-ATTRIBUTION.txt`。中文资料来自 CC-CEDICT / MDBG；日语资料来自 JMdict / EDRDG，原始版权归 James William BREEN 与 Electronic Dictionary Research and Development Group 所有。没有授予本项目对原始词典资料的独占版权。
