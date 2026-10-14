#!/usr/bin/env python3
"""Build reproducible exact-headword CC-CEDICT / JMdict comparison records.

This produces dictionary evidence, not EEG evidence or a semantic-equivalence
judgment. No simplified/traditional or Japanese character conversion is applied.
"""
from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import json
import re
import xml.etree.ElementTree as ET
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CJK_WORD = re.compile(r"^[\u3400-\u4dbf\u4e00-\u9fff]{2,4}$")
CEDICT = re.compile(r"^(\S+) (\S+) \[([^\]]+)\] /(.+)/$")
XML_LANG = "{http://www.w3.org/XML/1998/namespace}lang"


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def write_json(path, obj):
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def load_chinese(path):
    by_word = defaultdict(list)
    headers = []
    entry_count = 0
    with gzip.open(path, "rt", encoding="utf-8") as f:
        for line_number, raw in enumerate(f, 1):
            raw = raw.rstrip("\r\n")
            if raw.startswith("#"):
                headers.append(raw)
                continue
            m = CEDICT.fullmatch(raw)
            if not m:
                if raw:
                    raise ValueError(f"Unparsed CC-CEDICT line {line_number}: {raw!r}")
                continue
            entry_count += 1
            traditional, simplified, pinyin, gloss = m.groups()
            for word in sorted({traditional, simplified}):
                if not CJK_WORD.fullmatch(word):
                    continue
                role = ("traditional_and_simplified_identical" if traditional == simplified else
                        "traditional" if word == traditional else "simplified")
                by_word[word].append({
                    "source": "CC-CEDICT",
                    "source_line_number": line_number,
                    "source_raw_line": raw,
                    "traditional_headword": traditional,
                    "simplified_headword": simplified,
                    "matched_orthography": role,
                    "pinyin_numeric": pinyin,
                    "english_glosses": gloss.split("/"),
                })
    return by_word, {"parsed_entries": entry_count, "eligible_unique_headwords": len(by_word), "header": headers}


def children_text(node, tag):
    return [e.text or "" for e in node.findall(tag)]


def load_japanese(path, chinese_words):
    by_word = defaultdict(list)
    entry_count = 0
    matching_entries = 0
    # Internal DTD entities in the official source expand to their explanatory
    # values through ElementTree; source compressed bytes remain unmodified.
    with gzip.open(path, "rb") as f:
        for _, entry in ET.iterparse(f, events=("end",)):
            if entry.tag != "entry":
                continue
            entry_count += 1
            kanji_forms = [k for k in entry.findall("k_ele")
                           if k.findtext("keb") in chinese_words]
            if not kanji_forms:
                entry.clear()
                continue
            matching_entries += 1
            entry_id = entry.findtext("ent_seq")
            all_readings = []
            for reading in entry.findall("r_ele"):
                all_readings.append({
                    "kana": reading.findtext("reb"),
                    "restricted_to_headwords": children_text(reading, "re_restr"),
                    "no_kanji": reading.find("re_nokanji") is not None,
                    "reading_information": children_text(reading, "re_inf"),
                    "priority_markers": children_text(reading, "re_pri"),
                })
            all_senses = []
            inherited_pos = []
            for sense_number, sense in enumerate(entry.findall("sense"), 1):
                explicit_pos = children_text(sense, "pos")
                if explicit_pos:
                    inherited_pos = explicit_pos
                all_senses.append({
                    "source_sense_number": sense_number,
                    "restricted_to_headwords": children_text(sense, "stagk"),
                    "restricted_to_readings": children_text(sense, "stagr"),
                    "part_of_speech": list(inherited_pos),
                    "part_of_speech_explicit_in_source": bool(explicit_pos),
                    "fields": children_text(sense, "field"),
                    "usage_information": children_text(sense, "misc"),
                    "dialects": children_text(sense, "dial"),
                    "sense_information": children_text(sense, "s_inf"),
                    "english_glosses": [g.text or "" for g in sense.findall("gloss")
                                       if g.get(XML_LANG, "eng") == "eng"],
                })
            for k in kanji_forms:
                word = k.findtext("keb")
                applicable = [r for r in all_readings if not r["no_kanji"] and
                              (not r["restricted_to_headwords"] or word in r["restricted_to_headwords"])]
                kana = {r["kana"] for r in applicable}
                senses = [s for s in all_senses
                          if (not s["restricted_to_headwords"] or word in s["restricted_to_headwords"])
                          and (not s["restricted_to_readings"] or kana.intersection(s["restricted_to_readings"]))]
                if not applicable or not senses:
                    continue
                by_word[word].append({
                    "source": "JMdict_e",
                    "source_entry_id": entry_id,
                    "source_headword": word,
                    "headword_information": children_text(k, "ke_inf"),
                    "priority_markers": children_text(k, "ke_pri"),
                    "readings": applicable,
                    "senses": senses,
                })
            entry.clear()
    return by_word, {"parsed_entries": entry_count, "matching_entries": matching_entries,
                     "eligible_unique_headwords": len(by_word)}


def ranking(record, preferred, required):
    jp = record["japanese_entries"]
    priorities = {p for e in jp for p in e["priority_markers"]}
    nf = [int(p[2:]) for p in priorities if re.fullmatch(r"nf\d\d", p)]
    common = {"ichi1", "news1", "spec1", "gai1"}
    marked_common = len(priorities.intersection(common))
    obsolete = any("obsolete" in info or "outdated" in info for e in jp
                   for info in e["headword_information"])
    word = record["word"]
    return (0 if word in required else 1 if word in preferred else 2,
            1 if obsolete else 0,
            -marked_common,
            min(nf) if nf else 99,
            0 if any(e["matched_orthography"] != "traditional" for e in record["chinese_entries"]) else 1,
            len(word), word)


def to_csv(path, records):
    columns = ["group_id", "word", "character_count", "chinese_orthographies",
               "chinese_pinyin_numeric", "japanese_kana_readings", "chinese_english_glosses",
               "japanese_english_glosses", "japanese_part_of_speech", "japanese_fields",
               "cedict_line_numbers", "jmdict_entry_ids", "meaning_difference_exploration_candidate",
               "semantic_review_status", "eeg_evidence_status"]
    with path.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=columns)
        writer.writeheader()
        for record in records:
            c, j = record["chinese_entries"], record["japanese_entries"]
            unique = lambda seq: " | ".join(dict.fromkeys(str(x) for x in seq))
            writer.writerow({
                "group_id": record.get("group_id", ""), "word": record["word"],
                "character_count": len(record["word"]),
                "chinese_orthographies": unique(e["matched_orthography"] for e in c),
                "chinese_pinyin_numeric": unique(e["pinyin_numeric"] for e in c),
                "japanese_kana_readings": unique(r["kana"] for e in j for r in e["readings"]),
                "chinese_english_glosses": json.dumps([e["english_glosses"] for e in c], ensure_ascii=False),
                "japanese_english_glosses": json.dumps([s["english_glosses"] for e in j for s in e["senses"]], ensure_ascii=False),
                "japanese_part_of_speech": unique(p for e in j for s in e["senses"] for p in s["part_of_speech"]),
                "japanese_fields": unique(p for e in j for s in e["senses"] for p in s["fields"]),
                "cedict_line_numbers": unique(e["source_line_number"] for e in c),
                "jmdict_entry_ids": unique(e["source_entry_id"] for e in j),
                "meaning_difference_exploration_candidate": record["meaning_difference_exploration_candidate"],
                "semantic_review_status": record["semantic_review_status"],
                "eeg_evidence_status": record["eeg_evidence_status"],
            })


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--count", type=int, default=1000)
    parser.add_argument("--prefer-file", type=Path, help="Optional UTF-8 file of one exact word per line")
    parser.add_argument("--required-file", type=Path, help="Exact words required in the selected inventory; errors if absent")
    parser.add_argument("--meaning-exploration-file", type=Path, help="Words explicitly selected for meaning-difference exploration; not an equivalence verdict")
    args = parser.parse_args()
    out = ROOT / "lexicon"
    source = out / "sources"
    preferred = set(args.prefer_file.read_text(encoding="utf8").splitlines()) if args.prefer_file else set()
    required = set(args.required_file.read_text(encoding="utf8").splitlines()) if args.required_file else set()
    meaning_candidates = set(args.meaning_exploration_file.read_text(encoding="utf8").splitlines()) if args.meaning_exploration_file else set()
    chinese, cn_stats = load_chinese(source / "cedict.txt.gz")
    japanese, jp_stats = load_japanese(source / "JMdict_e.gz", chinese)
    records = []
    for word in sorted(japanese):
        records.append({
            "word": word,
            "match_rule": "exact_complete_dictionary_headword_unicode_no_character_conversion",
            "character_count": len(word),
            "chinese_entries": chinese[word],
            "japanese_entries": japanese[word],
            "meaning_difference_exploration_candidate": word in meaning_candidates,
            "semantic_review_status": "not_manually_reviewed_orthographic_match_only",
            "eeg_evidence_status": "dictionary_record_no_eeg_claim",
        })
    if len(records) < args.count:
        raise RuntimeError(f"Only {len(records)} exact words available; requested {args.count}")
    if required.difference(japanese):
        raise RuntimeError(f"Required words not in exact dictionary intersection: {sorted(required.difference(japanese))}")
    if len(required) > args.count:
        raise RuntimeError("More required words than target count")
    ranked = sorted(records, key=lambda r: ranking(r, preferred, required))
    selected = [dict(r, group_id=f"LEX{index:04d}") for index, r in enumerate(ranked[:args.count], 1)]
    write_json(out / "all-exact-matches.json", records)
    write_json(out / "selected-1000.json", selected)
    to_csv(out / "selected-1000.csv", selected)
    to_csv(out / "all-exact-matches.csv", records)
    exploration = [r for r in selected if r["meaning_difference_exploration_candidate"]]
    write_json(out / "meaning-difference-exploration.json", exploration)
    to_csv(out / "meaning-difference-exploration.csv", exploration)
    summary = {
        "count_unit": "distinct_exact_complete_dictionary_headword_unicode_strings",
        "chinese_source": cn_stats,
        "japanese_source": jp_stats,
        "all_exact_match_count": len(records),
        "selected_count": len(selected),
        "selected_character_lengths": dict(sorted(Counter(len(r["word"]) for r in selected).items())),
        "selected_chinese_orthography_labels": dict(Counter(e["matched_orthography"] for r in selected for e in r["chinese_entries"])),
        "selected_words_with_simplified_or_identical_chinese_entry": sum(any(e["matched_orthography"] != "traditional" for e in r["chinese_entries"]) for r in selected),
        "preferred_words_requested": sorted(preferred),
        "preferred_words_found": sorted(preferred.intersection(japanese)),
        "required_words_requested": sorted(required),
        "required_words_selected": sorted(required.intersection(r["word"] for r in selected)),
        "meaning_difference_exploration_candidates_selected": sorted(meaning_candidates.intersection(r["word"] for r in selected)),
        "build_arguments": {
            "count": args.count,
            "required_file": str(args.required_file.relative_to(ROOT)) if args.required_file else None,
            "prefer_file": str(args.prefer_file.relative_to(ROOT)) if args.prefer_file else None,
            "meaning_exploration_file": str(args.meaning_exploration_file.relative_to(ROOT)) if args.meaning_exploration_file else None,
        },
        "selection_wordlist_hashes": {str(p.relative_to(ROOT)): sha256(p) for p in [args.required_file, args.prefer_file, args.meaning_exploration_file] if p},
        "selection_order": "required_exact_words_first; preferred_exact_words_second; current_JMdict_orthography_before_obsolete; number_of_ichi1_news1_spec1_gai1_markers_descending; nf_band_ascending; Chinese_simplified_or_identical_first; length; Unicode",
        "selected_japanese_dictionary_fields": dict(Counter(field for r in selected for e in r["japanese_entries"] for s in e["senses"] for field in s["fields"])),
        "source_hashes": {name: sha256(source / name) for name in ["cedict.txt.gz", "JMdict_e.gz"]},
        "semantic_equivalence_review": "No individual bilingual semantic judgment performed; compare separate original English glosses.",
        "readings": "Chinese numeric-tone pinyin and Japanese kana copied from dictionary fields; not measured speech or EEG decoding.",
        "eeg": "This dictionary inventory alone contains no EEG recordings; attach independently verified EEG cases separately.",
        "license": "CC-BY-SA-4.0; source ownership retained; derived dictionary tables licensed under the same license.",
        "script_sha256": sha256(Path(__file__)),
    }
    write_json(out / "summary.json", summary)
    license_text = """Dictionary attribution and license

Chinese entries: CC-CEDICT, community-maintained Chinese-English dictionary,
published by MDBG. https://www.mdbg.net/chinese/dictionary?page=cc-cedict
Includes CEDICT contributions originally copyright 1997/1998 Paul Andrew Denisowski.

Japanese entries: JMdict (English version), compiled by the Electronic Dictionary
Research and Development Group. Copyright James William BREEN and the
Electronic Dictionary Research and Development Group.
https://www.edrdg.org/wiki/index.php/JMdict-EDICT_Dictionary_Project
License statement: https://www.edrdg.org/edrdg/licence.html

Both source dictionaries are distributed under Creative Commons
Attribution-ShareAlike 4.0 International (CC BY-SA 4.0):
https://creativecommons.org/licenses/by-sa/4.0/
Legal code: https://creativecommons.org/licenses/by-sa/4.0/legalcode

This collection extracts, groups and ranks exact headword matches. It retains
original pinyin, kana, glosses and source locators. The derived dictionary tables
are distributed under CC BY-SA 4.0. Original authors' ownership is retained;
no endorsement is implied. Download snapshots, license pages and SHA-256 hashes
are preserved in sources/. This license statement applies to this dictionary
collection; other EEG data retain their own dataset licenses.
"""
    (out / "LICENSE-ATTRIBUTION.txt").write_text(license_text, encoding="utf8")
    readme = f"""# 中日完整词形对照词库：{len(selected)} 个不同共享字形词

本表从 CC-CEDICT 与 JMdict_e 的完整词条精确相交中选取 {len(selected)} 个不同词形。两个原始词典有 **{len(records)}** 个符合条件的共同词形（2–4 个 CJK 汉字）。每个词形只占一组；未拆分复合词，未进行繁简转换、日本新旧字体转换或 Unicode 归一化替换。

这属于**词典资料对照**。每组保留中文原始数字声调拼音、日文原始假名读音，以及双方各自的英文释义。相同字形可能存在异义或多义：没有进行逐词人工语义核查，`semantic_review_status` 明确标为 `not_manually_reviewed_orthographic_match_only`。读音为词典标注；没有据此声称存在对应 EEG，`eeg_evidence_status` 标为 `dictionary_record_no_eeg_claim`。后续实际脑电证据需另行关联。

中文每项明确标出 `traditional`、`simplified` 或 `traditional_and_simplified_identical`，不把转换后的字当作原始共享字形。日语读音遵守 JMdict 的词形限制（`re_restr`），释义遵守 `stagk` / `stagr` 限制，并保留义项编号。JMdict 未重复写出的词性按该词条前一义项继承，同时保留是否原文显式给出的标记。

`selected-1000.csv` 为 Excel 可读 UTF-8 BOM 表；`selected-1000.json` 包含完整结构化证据；`all-exact-matches.*` 保留所有候选。`summary.json` 给出实际容量、筛选规则、不同字数及字形统计。原始压缩词典、下载来源、哈希和许可页面在 `sources/`。CC-CEDICT 用解压后行号定位；JMdict 用 `ent_seq` 词条 ID 与义项编号定位。

筛选优先采用 JMdict 原始常用标记和新闻频次档位；这些只代表日语词典的优先级信息，没有推断中文频率，也没有作跨语言常用度测量。若提供 `--required-file`，这些已核实存在于两个词典的完整词形必须进入表；若提供 `--prefer-file`，其余词优先从该表选取，再按固定词典优先级排序。命令的参数与词表应随结果保存。构建可复现：`python scripts/build_lexicon.py`；需固定此处保存的源文件版本，在线最新版本可能变化。

词典资料及派生表采用 CC BY-SA 4.0；详见 `LICENSE-ATTRIBUTION.txt`。中文资料来自 CC-CEDICT / MDBG；日语资料来自 JMdict / EDRDG，原始版权归 James William BREEN 与 Electronic Dictionary Research and Development Group 所有。没有授予本项目对原始词典资料的独占版权。
"""
    (out / "README.md").write_text(readme, encoding="utf8")
    print(json.dumps({k: summary[k] for k in ["all_exact_match_count", "selected_count", "selected_character_lengths", "selected_words_with_simplified_or_identical_chinese_entry"]}, ensure_ascii=False))


if __name__ == "__main__":
    main()
