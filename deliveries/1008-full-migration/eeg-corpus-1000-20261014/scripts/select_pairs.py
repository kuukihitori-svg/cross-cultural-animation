#!/usr/bin/env python3
"""Select trial-disjoint, exact-Hanzi lexical EEG examples from two studies.

No signal values, automatic translations, substring matching, or script conversion
are used. A sparse flow graph enforces one use per source trial and maximizes
distinct lexical labels before metadata-order tie breaking.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import csv
import hashlib
import importlib.metadata
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "deps"))
import jieba
import networkx as nx
from sudachipy import dictionary, tokenizer

HANZI = re.compile(r"^[\u3400-\u4dbf\u4e00-\u9fff]{2,4}$")
# These are lexical review flags, not an exhaustive bilingual dictionary.
# Only the two predeclared exclusions below affect the frozen formal subset.
AMBIGUOUS = {
    "先生": "Chinese honorific/man/husband; Japanese teacher or professional honorific",
    "大人": "Chinese adult/honorific; Japanese adult, with different pragmatic uses",
    "丈夫": "Chinese husband; Japanese sturdy/healthy (adjectival noun)",
    "工夫": "Chinese time/effort; Japanese ingenuity/device",
    "用意": "Chinese intention; Japanese preparation",
    "放心": "Chinese feel reassured; Japanese absent-mindedness",
    "皮肉": "Chinese skin and flesh; Japanese irony/sarcasm",
    "料理": "Chinese attend to/manage, sometimes cuisine; Japanese cooking/cuisine",
    "老婆": "Chinese wife; Japanese old woman",
    "得意": "Chinese pleased/proud; Japanese skilled/proud or regular customer",
    "迷惑": "Chinese bewilderment; Japanese trouble/nuisance",
    "結束": "Chinese bind/end (script-dependent); Japanese unity/binding",
    "人間": "Chinese human world; Japanese human/person",
    "便宜": "Chinese cheap/inexpensive; Japanese convenience/accommodation (べんぎ)",
    "工作": "Chinese work; Japanese crafting, fabrication or covert maneuvering",
    "手柄": "Chinese handle; Japanese meritorious achievement",
    "用心": "Chinese attentively/with care; Japanese caution/vigilance",
    "方便": "Chinese convenient; Japanese means/expedient, including Buddhist usage (ほうべん)",
    "得体": "Chinese appropriate/decorous; Japanese true identity/nature (えたい)",
    "多少": "Chinese how much/how many/some; Japanese somewhat/more or less",
    "主人": "Chinese owner/master/host; Japanese owner/master or one's husband",
    "意思": "Chinese meaning/intention; Japanese intention/will",
    "演出": "Chinese perform/performance; Japanese directing or staging",
    "裁判": "Chinese referee or adjudicate; Japanese judicial trial/adjudication",
    "到底": "Chinese after all/on earth; Japanese cannot possibly, used with negation",
    "不能": "Chinese cannot; Japanese inability, often a nominal or functional impairment",
    "趣味": "Chinese interest/taste or amusing quality; Japanese hobby/taste",
    "名人": "Chinese famous person; Japanese master/expert, also famous person",
    "肯定": "Chinese certainly/affirm; Japanese affirmation/positive acceptance",
}
CONSERVATIVE_EXCLUSIONS = {"先生", "丈夫"}
THEMES = {
    "教育与研究": "学校 大学 学生 科学 研究 学院 教室 教科 数学 化学 物理 生物 医学 哲学 文学 歴史 考古 学者 知識 教育 学習 学力 授業 図書 資料 実験 計算 証明 方法 理論 課題 専門 卒業 入学 学年 成績 図書館 日本語 英語 漢字 文字",
    "社会与工作": "社会 国家 政府 政治 経済 金融 企業 会社 工場 工業 農業 商業 事業 仕事 職場 職業 労働 産業 警察 法律 制度 文化 国際 日本 中国 世界 民族 人口 公共 会議 会場 会員 市場 貿易 投資 資本 利息 銀行 料金 価格 交通 事故 電車 鉄道 自動車 警察官",
    "身心与生命": "生命 感情 理解 記憶 意識 思考 心理 能力 精神 感覚 呼吸 健康 病院 医療 神経 脳波 脳 身体 感動 性格 感染 病気 感受 胃腸 血液 運動 筋肉 疲労 緊張 集中 反応 自信 不安 満足 安心 興味 感想 意欲 人生 育児",
    "自然与空间": "自然 宇宙 地球 太陽 月光 地理 地域 地方 都市 住宅 建築 海岸 海水 山水 森林 天気 気候 温度 空気 地下 地上 場所 位置 空間 距離 方向 東西 南北 中心 周囲 景色 河川 海洋 環境 地震 災害 光線 物体 水分 元素 金属 電気 電力",
    "时间与数量": "時間 期間 今日 昨日 明日 過去 現在 未来 年代 時代 年間 毎日 毎年 日常 今後 以前 以後 最初 最後 最近 最終 数量 数字 人数 全体 一部 半分 一般 一度 同時 当時 翌日 今回 最大 最小",
    "人际与生活": "生活 家族 家庭 家事 友人 友情 両親 父母 兄弟 姉妹 夫婦 男性 女性 子供 大人 老人 人物 名前 姓名 住所 出身 故郷 食品 食事 旅行 旅館 宿泊 休日 休暇 衣服 音楽 楽器 芸術 映画 演劇 写真 画像 動画 電話 携帯 手帳 眼鏡 財布 日記 食物",
    "行动与关系": "原因 結果 関係 目的 意味 内容 問題 解決 判断 決定 選択 条件 基準 基本 原則 行動 活動 行為 提出 開始 終了 発展 発生 変化 改善 成功 失敗 努力 協力 賛成 反対 確認 比較 対照 分類 結合 分離 共有 共通 説明 表現 表示 記録 記事 応用 使用 利用 参加 出席 接続 確率 可能 必要 重要 秘密 約束 完成 保持 表情 方法",
}
THEME_BY_WORD = {w: k for k, words in THEMES.items() for w in words.split()}


def dump(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def read_trials(path):
    payload = json.loads(path.read_text(encoding="utf-8"))
    records = payload if isinstance(payload, list) else payload["trials"]
    identifiers = [str(r.get("trial_id", r.get("id", ""))) for r in records]
    if any(not value for value in identifiers) or len(set(identifiers)) != len(records):
        raise ValueError(f"missing or duplicate trial identifiers: {path}")
    for record, identifier in zip(records, identifiers):
        record["trial_id"] = identifier
        if not isinstance(record.get("text"), str):
            raise ValueError(f"missing complete sentence text: {identifier}")
    return sorted(records, key=lambda r: (
        str(r.get("participant_id", "")), str(r.get("recording_id", "")),
        float(r.get("onset", r.get("onset_seconds", r.get("trial_index", 0)))),
        r["trial_id"],
    ))


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def hiragana(katakana):
    return "".join(chr(ord(c) - 0x60) if "ァ" <= c <= "ヶ" else c for c in katakana)


def tokenize_trials(trials, language, jp_modes="C"):
    token_index = defaultdict(list)
    annotations = defaultdict(lambda: {"readings_katakana": set(), "pos": set()})
    cache = {}
    jp = dictionary.Dictionary().tokenizer() if language == "ja" else None
    for record in trials:
        text = record["text"]
        if text not in cache:
            occurrences = []
            if language == "zh":
                # Dictionary-only segmentation is conservative for invented strings.
                for surface, start, end in jieba.tokenize(text, HMM=False):
                    if HANZI.fullmatch(surface):
                        occurrences.append({"word": surface, "start": start, "end": end})
            else:
                seen = set()
                for mode in jp_modes:
                    for morpheme in jp.tokenize(text, getattr(tokenizer.Tokenizer.SplitMode, mode)):
                        surface = morpheme.surface()
                        if HANZI.fullmatch(surface) and morpheme.part_of_speech()[0] in {"名詞", "形状詞", "副詞"}:
                            key = (surface, morpheme.begin(), morpheme.end())
                            if key in seen:
                                continue
                            seen.add(key)
                            pos = list(morpheme.part_of_speech())
                            occurrences.append({"word": surface, "start": morpheme.begin(), "end": morpheme.end(),
                                                "reading_katakana": morpheme.reading_form(), "pos": pos,
                                                "sudachi_split_mode": mode})
            cache[text] = occurrences
        record["lexical_occurrences"] = cache[text]
        record["lexical_tokens"] = sorted({v["word"] for v in cache[text]})
        for word in record["lexical_tokens"]:
            token_index[word].append(record["trial_id"])
        for item in cache[text]:
            if language == "ja":
                annotations[item["word"]]["readings_katakana"].add(item["reading_katakana"])
                annotations[item["word"]]["pos"].add(tuple(item["pos"]))
    return dict(token_index), annotations


def make_graph(cn_trials, jp_trials, cn_index, jp_index, words, limit=None, diversity=False, unique_words=False):
    graph = nx.DiGraph()
    cn_eligible = {t for word in words for t in cn_index[word]}
    jp_eligible = {t for word in words for t in jp_index[word]}
    cn_order = [r["trial_id"] for r in cn_trials if r["trial_id"] in cn_eligible]
    jp_order = [r["trial_id"] for r in jp_trials if r["trial_id"] in jp_eligible]
    maxcap = min(len(cn_order), len(jp_order))
    graph.add_edge("source", "gate", capacity=maxcap if limit is None else limit, weight=0)
    # One extra repeated-word edge must cost more than any possible metadata tie cost.
    diversity_cost = (len(cn_order) + len(jp_order) + 1) * (limit or maxcap) + 1
    for rank, trial in enumerate(cn_order):
        graph.add_edge("gate", ("cn", trial), capacity=1, weight=rank if diversity else 0)
    for rank, trial in enumerate(jp_order):
        graph.add_edge(("jp", trial), "sink", capacity=1, weight=rank if diversity else 0)
    for word in words:
        left, right, bulk = ("word_in", word), ("word_out", word), ("word_bulk", word)
        for trial in cn_index[word]:
            graph.add_edge(("cn", trial), left, capacity=1, weight=0)
        for trial in jp_index[word]:
            graph.add_edge(right, ("jp", trial), capacity=1, weight=0)
        capacity = 1 if unique_words else min(len(cn_index[word]), len(jp_index[word]))
        graph.add_edge(left, right, capacity=1 if diversity else capacity, weight=0)
        if diversity and capacity > 1:
            graph.add_edge(left, bulk, capacity=capacity - 1, weight=diversity_cost)
            graph.add_edge(bulk, right, capacity=capacity - 1, weight=0)
    return graph


def selected_pairs(flow, words, cn_lookup, jp_lookup):
    pairs = []
    for word in words:
        cn_ids = sorted(t for t in cn_lookup if flow.get(("cn", t), {}).get(("word_in", word), 0))
        jp_ids = sorted(t for t, n in flow.get(("word_out", word), {}).items() if n and isinstance(t, tuple) and t[0] == "jp")
        jp_ids = [t[1] for t in jp_ids]
        if len(cn_ids) != len(jp_ids):
            raise RuntimeError("word-flow conservation failed")
        for cn_id, jp_id in zip(cn_ids, jp_ids):
            cn, jp = cn_lookup[cn_id], jp_lookup[jp_id]
            pairs.append({
                "word": word,
                "theme_annotation": THEME_BY_WORD.get(word, "待人工主题分类"),
                "semantic_equivalence_confirmed": False,
                "lexical_review_status": "unreviewed",
                "semantic_ambiguity_flag": AMBIGUOUS.get(word),
                "chinese": cn,
                "japanese": jp,
                "shared_exact_tokens": sorted(set(cn["lexical_tokens"]) & set(jp["lexical_tokens"])),
                "comparison_status": "cross-study illustrative pair, not a matched experiment",
            })
    # Spread repeated labels across the output rather than presenting long blocks.
    groups = defaultdict(list)
    for pair in pairs:
        groups[pair["word"]].append(pair)
    ordered = []
    for i in range(max((len(g) for g in groups.values()), default=0)):
        for word in words:
            if i < len(groups[word]):
                ordered.append(groups[word][i])
    for index, pair in enumerate(ordered, 1):
        pair["case_id"] = f"EEGPAIR-{index:04d}"
    return ordered


def counts(records, field):
    return dict(sorted(Counter(str(r.get(field, "missing")) for r in records).items()))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--chinese", type=Path, default=ROOT / "catalog/chinese-trials.json")
    parser.add_argument("--japanese", type=Path, default=ROOT / "catalog/japanese-trials.json")
    parser.add_argument("--output", type=Path, default=ROOT / "catalog/pairing")
    parser.add_argument("--target", type=int, default=1000)
    parser.add_argument("--word-policy", choices=("unique", "repeat"), default="unique", help="unique: at most one case per complete word; repeat: different source trials may share labels")
    parser.add_argument("--japanese-modes", choices=("C", "B", "A", "ABC"), default="C", help="dictionary split modes; ABC pools complete dictionary tokens, never arbitrary substrings")
    parser.add_argument("--include-ambiguous", action="store_true", help="include the predeclared 先生/丈夫 exclusions; requires explicit semantic review")
    args = parser.parse_args()
    if args.target < 1:
        parser.error("--target must be positive")
    args.output.mkdir(parents=True, exist_ok=True)
    cn_trials, jp_trials = read_trials(args.chinese), read_trials(args.japanese)
    cn_lookup = {r["trial_id"]: r for r in cn_trials}
    jp_lookup = {r["trial_id"]: r for r in jp_trials}
    cn_index, _ = tokenize_trials(cn_trials, "zh")
    jp_index, jp_annotation = tokenize_trials(jp_trials, "ja", args.japanese_modes)
    shared_words = sorted(set(cn_index) & set(jp_index))
    words = [w for w in shared_words if args.include_ambiguous or w not in CONSERVATIVE_EXCLUSIONS]
    dump(args.output / "lexical-candidates.json", [{
        "word": word,
        "chinese_trials": len(cn_index[word]), "japanese_trials": len(jp_index[word]),
        "cartesian_candidate_pairs": len(cn_index[word]) * len(jp_index[word]),
        "chinese_unique_sentences": len({cn_lookup[t]["text"] for t in cn_index[word]}),
        "japanese_unique_asr_labels": len({jp_lookup[t]["text"] for t in jp_index[word]}),
        "japanese_dictionary_readings_katakana": sorted(jp_annotation[word]["readings_katakana"]),
        "japanese_dictionary_readings_hiragana": sorted({hiragana(r) for r in jp_annotation[word]["readings_katakana"]}),
        "japanese_dictionary_pos": [list(p) for p in sorted(jp_annotation[word]["pos"])],
        "reading_status": "dictionary annotation, not listened pronunciation or EEG decoding",
        "theme_annotation": THEME_BY_WORD.get(word, "待人工主题分类"),
        "semantic_ambiguity_flag": AMBIGUOUS.get(word),
        "eligible_for_selection": word in words,
        "chinese_trial_ids": cn_index[word], "japanese_trial_ids": jp_index[word],
    } for word in shared_words])
    print(json.dumps({"phase": "tokenized", "chinese_trials": len(cn_trials), "japanese_trials": len(jp_trials),
                      "shared_words": len(shared_words), "eligible_words": len(words)}, ensure_ascii=False), flush=True)
    capacity_graph = make_graph(cn_trials, jp_trials, cn_index, jp_index, words)
    capacity = int(nx.maximum_flow_value(capacity_graph, "source", "sink", flow_func=nx.algorithms.flow.preflow_push)) if words else 0
    unique_graph = make_graph(cn_trials, jp_trials, cn_index, jp_index, words, unique_words=True)
    unique_capacity = int(nx.maximum_flow_value(unique_graph, "source", "sink", flow_func=nx.algorithms.flow.preflow_push)) if words else 0
    selection_capacity = unique_capacity if args.word_policy == "unique" else capacity
    target = min(args.target, selection_capacity)
    print(json.dumps({"phase": "capacity", "trial_disjoint_capacity": capacity, "distinct_word_and_trial_capacity": unique_capacity, "selection_target": target}), flush=True)
    graph = make_graph(cn_trials, jp_trials, cn_index, jp_index, words, target, diversity=True, unique_words=args.word_policy == "unique")
    if target:
        # Fixed demand prevents an arbitrary smaller flow from being selected.
        graph.nodes["source"]["demand"] = -target
        graph.nodes["sink"]["demand"] = target
        _, flow = nx.network_simplex(graph)
        cases = selected_pairs(flow, words, cn_lookup, jp_lookup)
    else:
        cases = []
    if len(cases) != target:
        raise RuntimeError("selected case count differs from target flow")
    for side in ("chinese", "japanese"):
        identifiers = [p[side]["trial_id"] for p in cases]
        if len(set(identifiers)) != len(identifiers):
            raise RuntimeError(f"source trial reused on {side}")
    if args.word_policy == "unique" and len({c["word"] for c in cases}) != len(cases):
        raise RuntimeError("a complete word was reused despite unique-word policy")
    for case in cases:
        word = case["word"]
        for side in ("chinese", "japanese"):
            if word not in case[side]["lexical_tokens"]:
                raise RuntimeError("selected word is not a complete exact token")
        case["dictionary_readings_katakana"] = sorted(jp_annotation[word]["readings_katakana"])
        case["dictionary_readings_hiragana"] = sorted({hiragana(r) for r in jp_annotation[word]["readings_katakana"]})
    dump(args.output / "cases.json", cases)
    fields = ["case_id", "word", "theme_annotation", "chinese_trial_id", "chinese_text", "chinese_participant_id", "chinese_recording_id", "chinese_trial_index", "japanese_trial_id", "japanese_text", "japanese_participant_id", "japanese_recording_id", "japanese_trial_index", "japanese_onset_seconds", "dictionary_readings_hiragana", "lexical_review_status", "semantic_equivalence_confirmed"]
    with (args.output / "pairs.csv").open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        for pair in cases:
            row = {f: pair.get(f, "") for f in fields}
            for side in ("chinese", "japanese"):
                for field in ("trial_id", "text", "participant_id", "recording_id", "trial_index"):
                    row[f"{side}_{field}"] = pair[side].get(field, "")
            row["japanese_onset_seconds"] = pair["japanese"].get("onset_seconds", pair["japanese"].get("onset", ""))
            row["dictionary_readings_hiragana"] = ";".join(pair["dictionary_readings_hiragana"])
            writer.writerow(row)
    selected_cn = [c["chinese"] for c in cases]
    selected_jp = [c["japanese"] for c in cases]
    summary = {
        "schema_version": 1,
        "requested_trial_pairs": args.target,
        "requested_distinct_words": args.target if args.word_policy == "unique" else None,
        "selected_trial_pairs": len(cases),
        "goal_reached": len(cases) == args.target,
        "trial_disjoint_candidate_capacity": capacity,
        "distinct_word_and_trial_capacity": unique_capacity,
        "additional_trial_disjoint_capacity": capacity - len(cases),
        "additional_distinct_word_capacity": unique_capacity - len(cases),
        "distinct_word_goal_shortfall": max(0, args.target - unique_capacity) if args.word_policy == "unique" else None,
        "source_chinese_trials": len(cn_trials), "source_japanese_trials": len(jp_trials),
        "source_chinese_unique_complete_hanzi_tokens": len(cn_index),
        "source_japanese_unique_complete_hanzi_tokens": len(jp_index),
        "unique_chinese_selected_trials": len({r["trial_id"] for r in selected_cn}),
        "unique_japanese_selected_trials": len({r["trial_id"] for r in selected_jp}),
        "unique_chinese_selected_sentences": len({r["text"] for r in selected_cn}),
        "unique_japanese_selected_asr_labels": len({r["text"] for r in selected_jp}),
        "shared_complete_hanzi_word_count": len(shared_words),
        "eligible_shared_word_count": len(words),
        "selected_unique_word_count": len({c["word"] for c in cases}),
        "selected_word_counts": dict(sorted(Counter(c["word"] for c in cases).items())),
        "unselected_eligible_words": sorted(set(words) - {c["word"] for c in cases}),
        "excluded_ambiguous_words": {w: AMBIGUOUS[w] for w in shared_words if w in AMBIGUOUS and w not in words},
        "flagged_selected_words": {w: AMBIGUOUS[w] for w in sorted({c["word"] for c in cases}) if w in AMBIGUOUS},
        "theme_annotations_counts": dict(sorted(Counter(c["theme_annotation"] for c in cases).items())),
        "chinese_participants": counts(selected_cn, "participant_id"),
        "japanese_participants": counts(selected_jp, "participant_id"),
        "chinese_recordings": counts(selected_cn, "recording_id"),
        "japanese_recordings": counts(selected_jp, "recording_id"),
        "chinese_source_sentence_categories": counts(selected_cn, "sentence_category"),
        "inputs": {"chinese_path": str(args.chinese), "chinese_sha256": sha256(args.chinese),
                   "japanese_path": str(args.japanese), "japanese_sha256": sha256(args.japanese)},
        "software_versions": {p: importlib.metadata.version(p) for p in ("jieba", "SudachiPy", "SudachiDict-core", "networkx")},
        "selection": {
            "chinese_tokenization": "jieba default dictionary, HMM=False; complete 2–4 CJK ideographs only",
            "japanese_tokenization": f"Sudachi core SplitMode.{args.japanese_modes}, 名詞/形状詞/副詞; complete 2–4 CJK ideographs only",
            "orthography": "exact original Unicode token identity; no simplified/traditional conversion or substring search",
            "objective": "maximum distinct selected words, then minimum sum of stable source metadata ranks",
            "source_trial_policy": "each Chinese and Japanese source trial appears at most once; no multiple-window count inflation",
            "word_policy": args.word_policy,
            "signals": "not inspected during selection",
        },
        "interpretation_limits": [
            "1000 paired EEG trials do not mean 1000 different words or 1000 participants.",
            "A shared written token is a search label, not proof of semantic equivalence.",
            "Japanese labels are dataset ASR outputs, not manually verified utterances.",
            "Dictionary reading annotations are not EEG-decoded speech or confirmed pronunciation.",
            "Whole-sentence/covert-task epochs are not isolated or time-locked target-word responses.",
            "Different studies, participants, acquisition and tasks do not support causal language-system comparisons.",
            "Theme labels are provisional display annotations; all selected cases require lexical/semantic review.",
            "Chinese and Japanese catalog availability does not certify that signal extraction succeeded; signal QC is separate.",
        ],
    }
    dump(args.output / "pairing-summary.json", summary)
    report = ["# 中日 EEG 词项与试次配对计划", "", f"目标：{args.target} 个不同共享完整词，每词一组对照；实际选择：{len(cases)} 组。" if args.word_policy == "unique" else f"目标：{args.target} 组不同来源试次对照；实际选择：{len(cases)} 组。",
              f"共发现 {len(shared_words)} 个完整同形汉字词；按预先固定保守清单排除「先生、丈夫」后 {len(words)} 个；选择中覆盖 {summary['selected_unique_word_count']} 个不同词。",
              f"每侧试次各使用一次；同时不同词且不同来源试次的最大容量 {unique_capacity}。允许重复词的不同试次容量另为 {capacity}，不能用来填补不同词目标。", "",
              "词项以完整原句里的字典分词为单位，不跨边界取子串、不作简繁转换、不依据 EEG 波形挑选。最小费用流优先不同词覆盖，再按稳定来源元数据排序决策。", "",
              "`cases.json` 保存完整来源及分词位置，`pairs.csv` 供表格检索，`lexical-candidates.json` 记录候选容量与字典读音。", "",
              "这是一份待 EEG 提取、信号质检和语义审核的搜索配对清单。不同研究的整句试次不能当作已控制的中日词级实验。ASR 和读音注释均未替代听校。", "",
              "## 本次词项主题注释（尚待人工核对）", ""]
    report.extend(f"- {name}：{n} 对" for name, n in summary["theme_annotations_counts"].items())
    report.extend(["", "## 解释范围", ""])
    report.extend(f"- {line}" for line in summary["interpretation_limits"])
    (args.output / "PAIRING_PLAN.md").write_text("\n".join(report) + "\n", encoding="utf-8")
    print(json.dumps({k: summary[k] for k in ("selected_trial_pairs", "selected_unique_word_count", "trial_disjoint_candidate_capacity", "distinct_word_and_trial_capacity", "unique_chinese_selected_trials", "unique_japanese_selected_trials", "unique_chinese_selected_sentences", "unique_japanese_selected_asr_labels")}, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
