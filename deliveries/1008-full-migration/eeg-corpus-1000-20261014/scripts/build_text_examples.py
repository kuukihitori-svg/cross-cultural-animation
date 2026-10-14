#!/usr/bin/env python3
"""Reproducible exact-token examples from the original Tatoeba detailed exports.

All examples are source sentences; this program never synthesizes sentences.
Candidate selection uses metadata and dictionary tokens, not EEG measurements.
"""
from __future__ import annotations

import argparse
import bz2
import csv
import hashlib
import importlib.metadata
import json
import pathlib
import re
import sys
import time
import urllib.parse
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parents[1]
OUT = ROOT / "text-examples"
SOURCE = OUT / "source"
sys.path.insert(0, str(ROOT / "deps"))
HAN = re.compile(r"^[\u3400-\u4dbf\u4e00-\u9fff]{2,4}$")
LICENSE_URL = "https://creativecommons.org/licenses/by/2.0/fr/"
URLS = {
    "cmn_sentences_detailed.tsv.bz2": "https://downloads.tatoeba.org/exports/per_language/cmn/cmn_sentences_detailed.tsv.bz2",
    "jpn_sentences_detailed.tsv.bz2": "https://downloads.tatoeba.org/exports/per_language/jpn/jpn_sentences_detailed.tsv.bz2",
    "downloads.html": "https://tatoeba.org/en/downloads",
    "terms_of_use.html": "https://tatoeba.org/en/terms_of_use",
}


def dump(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def acquire():
    """Download with inherited environment proxy and ordinary TLS validation."""
    SOURCE.mkdir(parents=True, exist_ok=True)
    manifest = []
    existing = SOURCE / "download-manifest.json"
    previous = {pathlib.Path(x["path"]).name: x for x in json.loads(existing.read_text())} if existing.exists() else {}
    for name, url in URLS.items():
        path = SOURCE / name
        headers = previous.get(name, {}).get("headers", {})
        if not path.exists():
            for attempt in range(3):
                try:
                    with urllib.request.urlopen(url, timeout=15) as response:
                        data = response.read()
                        headers = {k: v for k, v in response.headers.items() if k.lower() in {"date", "content-type", "content-length", "etag", "last-modified"}}
                    path.write_bytes(data)
                    break
                except Exception:
                    if attempt == 2:
                        raise
        data = path.read_bytes()
        manifest.append({"path": str(path.relative_to(OUT)), "url": url, "sha256": hashlib.sha256(data).hexdigest(), "bytes": len(data), "headers": headers})
    dump(existing, manifest)


def tokenize_chinese(text):
    import jieba
    return [{"surface": word, "start_char": start, "end_char": end} for word, start, end in jieba.tokenize(text, mode="default", HMM=False)]


def japanese_tokenizer():
    from sudachipy import dictionary, tokenizer
    instance = dictionary.Dictionary().create()
    mode = tokenizer.Tokenizer.SplitMode.C

    def segment(text):
        return [{"surface": token.surface(), "start_char": token.begin(), "end_char": token.end(), "part_of_speech": list(token.part_of_speech())} for token in instance.tokenize(text, mode)]

    return segment


def index_language(lang, segment):
    source_path = SOURCE / (lang + "_sentences_detailed.tsv.bz2")
    by_word = {}
    counts = {"rows": 0, "eligible_owned_sentences": 0, "excluded_without_owner": 0, "excluded_length": 0, "bad_rows": 0}
    t0 = time.monotonic()
    with bz2.open(source_path, "rt", encoding="utf-8", newline="") as stream:
        for line_number, line in enumerate(stream, 1):
            counts["rows"] += 1
            fields = line.rstrip("\r\n").split("\t")
            if len(fields) != 6 or fields[1] != lang:
                counts["bad_rows"] += 1
                continue
            sentence_id, _, text, owner, date_added, date_modified = fields
            if owner in {"", "\\N"}:
                counts["excluded_without_owner"] += 1
                continue
            if not 6 <= len(text) <= 160:
                counts["excluded_length"] += 1
                continue
            counts["eligible_owned_sentences"] += 1
            tokens = segment(text)
            selected_tokens = [token for token in tokens if HAN.fullmatch(token["surface"])]
            for token in selected_tokens:
                word = token["surface"]
                if text[token["start_char"]:token["end_char"]] != word:
                    raise ValueError("Tokenizer offsets do not reproduce the original source text")
                previous = by_word.get(word)
                if previous and int(previous["sentence_id"]) <= int(sentence_id):
                    continue
                by_word[word] = {
                    "word": word,
                    "sentence_id": int(sentence_id),
                    "language": lang,
                    "text": text,
                    "attributed_username": owner,
                    "attribution_field_meaning": "Current sentence owner as supplied by the detailed export; original author/revision history has not been reconstructed.",
                    "profile_url": "https://tatoeba.org/en/user/profile/" + urllib.parse.quote(owner, safe=""),
                    "sentence_url": "https://tatoeba.org/en/sentences/show/" + sentence_id,
                    "date_added_raw": date_added,
                    "date_modified_raw": date_modified,
                    "export_archive": str(source_path.relative_to(OUT)),
                    "export_line_one_based": line_number,
                    "source_raw_tsv": line.rstrip("\r\n"),
                    "license": "CC BY 2.0 FR",
                    "license_url": LICENSE_URL,
                    "text_modified": False,
                    "token_match": token,
                    "segmented_token_surfaces": [item["surface"] for item in tokens],
                    "human_language_quality_reviewed": False,
                }
            if line_number % 50000 == 0:
                print(json.dumps({"language": lang, "rows": line_number, "words": len(by_word), "seconds": round(time.monotonic() - t0, 2)}), flush=True)
    counts["distinct_2_to_4_han_token_surfaces"] = len(by_word)
    counts["elapsed_seconds"] = round(time.monotonic() - t0, 2)
    return dict(sorted(by_word.items())), counts


def candidate_words(path):
    """Accept a dictionary candidate list, map, or CSV with a word/headword column."""
    if path is None:
        return None
    if path.suffix == ".csv":
        with path.open(encoding="utf-8-sig", newline="") as stream:
            rows = list(csv.DictReader(stream))
    else:
        obj = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(obj, dict):
            for key in ["candidates", "entries", "words", "rows", "lexicon", "pairs"]:
                if key in obj:
                    rows = obj[key]
                    break
            else:
                return set(obj)
        else:
            rows = obj
    result = set()
    for row in rows:
        if isinstance(row, str):
            result.add(row)
        elif isinstance(row, dict):
            for key in ["word", "headword", "shared_word", "surface", "written_form", "kanji"]:
                if key in row:
                    value = row[key]
                    if isinstance(value, str):
                        result.add(value)
                        break
            else:
                raise ValueError("Unrecognized candidate row keys: " + str(list(row)))
        else:
            raise ValueError("Unsupported candidate item")
    return result


def build_pairs(cn, jp, candidates=None):
    common = set(cn).intersection(jp)
    if candidates is not None:
        common.intersection_update(candidates)
    rows = []
    for word in sorted(common):
        rows.append({
            "word": word,
            "chinese": cn[word],
            "japanese": jp[word],
            "relationship": "Independent real usage examples of the same exact written dictionary token.",
            "translation_pair_verified": False,
            "meaning_equivalence_reviewed": False,
            "eeg_attached": False,
        })
    return rows


def portal_example(example):
    if example is None:
        return None
    return {**example, "username": example["attributed_username"], "url": example["sentence_url"], "source_raw": example["source_raw_tsv"], "source_type": "Tatoeba", "label_is_asr": False}


def eeg_label_example(word, language, case):
    trial = case[language]
    occurrence = next(item for item in trial["lexical_occurrences"] if item["word"] == word)
    text = trial["text"]
    if text[occurrence["start"]:occurrence["end"]] != word:
        raise ValueError("EEG catalog token does not match original text")
    japanese = language == "japanese"
    trial_id = trial["trial_id"]
    if japanese:
        source_url = trial["source_events_url"]
        source_location = {"events_path": trial["source_events_path"], "line_one_based": trial["source_event_line_number"], "sample": trial["sample"], "source_raw_tsv": trial["source_event_raw"]}
        license_name = "CC0"
        license_source = "catalog/japanese-sources/dataset_description.json"
        citation = "EEG-Speech Brain Decoding Dataset, NEMAR on007808 v1.0.0, DOI 10.82901/nemar.on007808"
    else:
        source_url = "https://s3.amazonaws.com/openneuro.org/ds005170/textdataset/split_data_" + str(trial["run"]) + ".xlsx"
        source_location = {"workbook_path": "textdataset/split_data_" + str(trial["run"]) + ".xlsx", "cell": "A" + str(trial["excel_row_one_based"]), "official_fif_file": trial["official_fif_file"], "metadata_field": "Word", "retained_epoch_zero": trial["retained_epoch_zero"], "original_trial_zero": trial["original_trial_zero"]}
        description_path = SOURCE / "chisco-dataset_description.json"
        catalog_description_path = ROOT / "catalog" / "chinese-sources" / "dataset_description.json"
        if not description_path.exists() and catalog_description_path.exists():
            description_path.write_bytes(catalog_description_path.read_bytes())
        description = json.loads(description_path.read_text()) if description_path.exists() else {}
        license_name = description.get("License", "not independently checked in this text-example build")
        license_source = "text-examples/source/chisco-dataset_description.json" if description_path.exists() else "See source dataset license; no license inference made."
        citation = "Chisco, Zhang et al. 2024, DOI 10.1038/s41597-024-04114-1, OpenNeuro ds005170 v1.0.1"
    return {
        "word": word,
        "text": text,
        "sentence_id": trial_id,
        "trial_id": trial_id,
        "language": "jpn" if japanese else "cmn",
        "username": None,
        "attribution": citation,
        "url": source_url,
        "source_type": "EEG_trial_label",
        "source_dataset": "on007808" if japanese else "ds005170",
        "source_snapshot": trial.get("dataset_version") if japanese else trial["snapshot_ref"],
        "source_location": source_location,
        "source_raw": trial["source_event_raw"] if japanese else text,
        "token_match": {"surface": word, "start_char": occurrence["start"], "end_char": occurrence["end"]},
        "label_is_asr": japanese,
        "asr_label_verified_by_listening": False if japanese else None,
        "text_modified": False,
        "human_language_quality_reviewed": False,
        "license": license_name,
        "license_url": "https://creativecommons.org/publicdomain/zero/1.0/" if license_name == "CC0" else None,
        "license_source": license_source,
        "eeg_case_id": case["case_id"],
        "scope": "Source trial label; the quoted sentence is not an independently transcribed or reviewed spoken utterance. No word-specific onset is inferred.",
    }


def selected_examples(cn, jp, path, eeg_cases_file=None):
    selected = candidate_words(path)
    selection_data = json.loads(path.read_text()) if path.suffix == ".json" else []
    group_ids = {row["word"]: row.get("group_id") for row in selection_data} if isinstance(selection_data, list) and selection_data and isinstance(selection_data[0], dict) else {}
    rows = []
    for word in sorted(selected):
        cn_ex, jp_ex = cn.get(word), jp.get(word)
        rows.append({
            "word": word,
            "group_id": group_ids.get(word),
            "chinese": cn_ex,
            "japanese": jp_ex,
            "coverage": "both" if cn_ex and jp_ex else "chinese_only" if cn_ex else "japanese_only" if jp_ex else "neither",
            "missing_side_reason": "No named-owner sentence with a matching full dictionary token in this export and filter configuration." if not (cn_ex and jp_ex) else None,
            "translation_pair_verified": False,
            "meaning_equivalence_reviewed": False,
            "eeg_attached": False,
        })
    summary = {
        "selected_unique_words": len(selected),
        "both_tatoeba_examples": sum(row["coverage"] == "both" for row in rows),
        "chinese_only": sum(row["coverage"] == "chinese_only" for row in rows),
        "japanese_only": sum(row["coverage"] == "japanese_only" for row in rows),
        "neither": sum(row["coverage"] == "neither" for row in rows),
        "unique_chinese_sentence_ids": len({row["chinese"]["sentence_id"] for row in rows if row["chinese"]}),
        "unique_japanese_sentence_ids": len({row["japanese"]["sentence_id"] for row in rows if row["japanese"]}),
        "source_selection_file": str(path),
        "sentence_reuse": "Each group is a different written word; one original sentence can illustrate more than one group. These counts must not be described as independent sentence or EEG trials.",
        "unreviewed": "Source language labels, grammaticality, semantic correspondence, original authorship history and suitability for experimental stimuli have not been independently reviewed.",
    }
    dump(OUT / "selected-1000-examples.json", rows)
    dump(OUT / "selected-1000-summary.json", summary)
    with (OUT / "selected-1000-examples.csv").open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(["word", "coverage", "chinese_sentence", "chinese_sentence_id", "chinese_attributed_username", "chinese_source_url", "japanese_sentence", "japanese_sentence_id", "japanese_attributed_username", "japanese_source_url", "license", "license_url", "translation_pair_verified", "eeg_attached"])
        for row in rows:
            cn_ex, jp_ex = row["chinese"] or {}, row["japanese"] or {}
            writer.writerow([row["word"], row["coverage"], cn_ex.get("text", ""), cn_ex.get("sentence_id", ""), cn_ex.get("attributed_username", ""), cn_ex.get("sentence_url", ""), jp_ex.get("text", ""), jp_ex.get("sentence_id", ""), jp_ex.get("attributed_username", ""), jp_ex.get("sentence_url", ""), "CC BY 2.0 FR", LICENSE_URL, False, False])
    cases = {case["word"]: case for case in json.loads(eeg_cases_file.read_text())} if eeg_cases_file else {}
    combined = []
    for row in rows:
        entry = {**row, "chinese": portal_example(row["chinese"]), "japanese": portal_example(row["japanese"])}
        entry["tatoeba_coverage"] = row["coverage"]
        entry["tatoeba_missing_side_reason"] = row["missing_side_reason"]
        for language in ["chinese", "japanese"]:
            if entry[language] is None and row["word"] in cases:
                entry[language] = eeg_label_example(row["word"], language, cases[row["word"]])
        entry["coverage"] = "both" if entry["chinese"] and entry["japanese"] else "chinese_only" if entry["chinese"] else "japanese_only" if entry["japanese"] else "neither"
        entry["missing_side_reason"] = None if entry["coverage"] == "both" else "No source sentence under the recorded Tatoeba filters and no matched EEG trial-label fallback; dictionary-only comparison remains available."
        entry["source_scope"] = "Two independently sourced texts showing the exact token; no translation-pair or semantic-equivalence claim. EEG source labels are explicitly marked, including Japanese ASR status."
        combined.append(entry)
    dump(OUT / "selected-examples.json", combined)
    with (OUT / "selected-examples.csv").open("w", encoding="utf-8-sig", newline="") as stream:
        fieldnames = ["word", "group_id", "coverage"]
        for language in ["chinese", "japanese"]:
            fieldnames += [language + "_" + key for key in ["text", "sentence_id", "username", "url", "source_type", "label_is_asr", "license", "license_url"]]
        writer = csv.DictWriter(stream, fieldnames=fieldnames)
        writer.writeheader()
        for row in combined:
            flat = {key: row[key] for key in ["word", "group_id", "coverage"]}
            for language in ["chinese", "japanese"]:
                example = row[language] or {}
                flat.update({language + "_" + key: example.get(key, "") for key in ["text", "sentence_id", "username", "url", "source_type", "label_is_asr", "license", "license_url"]})
            writer.writerow(flat)
    combined_summary = {
        "unique_word_groups": len(combined),
        "both_tatoeba": summary["both_tatoeba_examples"],
        "eeg_trial_label_fallback_groups": sum(any(row[language] and row[language]["source_type"] == "EEG_trial_label" for language in ["chinese", "japanese"]) for row in combined),
        "both_original_source_texts": sum(row["coverage"] == "both" for row in combined),
        "remaining_partial_or_absent_text_words": [row["word"] for row in combined if row["coverage"] != "both"],
        "eeg_cases_file": str(eeg_cases_file) if eeg_cases_file else None,
        "scope": "Different written dictionary words, not 1000 independent EEG contrasts. EEG trial labels are a separate source type and Japanese labels are author-supplied ASR without audio review.",
    }
    dump(OUT / "selected-examples-summary.json", combined_summary)
    summary["portal_source_coverage"] = combined_summary
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--candidate-file", type=pathlib.Path)
    parser.add_argument("--selected-file", type=pathlib.Path, help="Write all selected words with explicit missing-side fields while retaining the full candidate pool.")
    parser.add_argument("--eeg-cases-file", type=pathlib.Path, help="Optional original trial labels as explicitly identified fallback for selected words with a missing Tatoeba side.")
    parser.add_argument("--reuse-index", action="store_true")
    args = parser.parse_args()
    acquire()
    cn_path, jp_path = OUT / "chinese-token-examples.json", OUT / "japanese-token-examples.json"
    if args.reuse_index and cn_path.exists() and jp_path.exists():
        cn, jp = json.loads(cn_path.read_text()), json.loads(jp_path.read_text())
        counts = json.loads((OUT / "index-summary.json").read_text())["source_counts"]
    else:
        cn, cn_counts = index_language("cmn", tokenize_chinese)
        dump(cn_path, cn)
        jp, jp_counts = index_language("jpn", japanese_tokenizer())
        dump(jp_path, jp)
        counts = {"cmn": cn_counts, "jpn": jp_counts}
    candidates = candidate_words(args.candidate_file)
    pairs = build_pairs(cn, jp, candidates)
    dump(OUT / "shared-token-example-pairs.json", pairs)
    with (OUT / "shared-token-example-pairs.csv").open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(["word", "chinese_sentence", "chinese_sentence_id", "chinese_username", "chinese_url", "japanese_sentence", "japanese_sentence_id", "japanese_username", "japanese_url", "license", "license_url", "translation_pair_verified", "eeg_attached"])
        for row in pairs:
            cn_ex, jp_ex = row["chinese"], row["japanese"]
            writer.writerow([row["word"], cn_ex["text"], cn_ex["sentence_id"], cn_ex["attributed_username"], cn_ex["sentence_url"], jp_ex["text"], jp_ex["sentence_id"], jp_ex["attributed_username"], jp_ex["sentence_url"], "CC BY 2.0 FR", LICENSE_URL, False, False])
    summary = {
        "source_counts": counts,
        "pair_count": len(pairs),
        "candidate_file": str(args.candidate_file) if args.candidate_file else None,
        "candidate_count": len(candidates) if candidates is not None else None,
        "selection": "For each exact surface word, the lowest numerical sentence ID with a named current owner and sentence length 6–160 characters. Chinese jieba dictionary segmentation with HMM=False; Japanese Sudachi longest dictionary token (SplitMode.C). Exact source tokens only, 2–4 Han characters, without simplified/traditional conversion or normalized Japanese forms.",
        "tokenizer_versions": {name: importlib.metadata.version(name) for name in ["jieba", "SudachiPy", "SudachiDict-core"]},
        "license": "CC BY 2.0 FR",
        "license_source": "https://tatoeba.org/en/downloads",
        "attribution_limit": "The detailed export supplies the current owner, not an independently reconstructed original author. Each example retains that username, source sentence URL, dates, original raw TSV, and archive line. An owner field can change through adoption or editing.",
        "scope": "Source usage examples, not EEG trials and not verified translation pairs. Dictionary meanings, reading variants, homograph sense relations, and sentence quality require review before experimental stimulus use.",
    }
    dump(OUT / "index-summary.json", summary)
    if args.selected_file:
        summary["selected_examples"] = selected_examples(cn, jp, args.selected_file, args.eeg_cases_file)
    print(json.dumps(summary, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
