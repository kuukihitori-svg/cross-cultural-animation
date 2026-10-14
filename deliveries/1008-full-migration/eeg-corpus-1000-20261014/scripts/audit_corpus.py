#!/usr/bin/env python3
"""Independent offline audit. Imports no catalogue, pairing or extractor module.

Decode EDF/FIFF bytes afresh and compare complete source records with saved
trial counts, calibration, events, dictionary entries, and lexical boundaries.
Audit outputs never turn dictionary-only entries into EEG evidence.
"""
from __future__ import annotations
import argparse
import bz2
import csv
import gzip
import hashlib
import json
import math
import re
import struct
import sys
import traceback
import xml.etree.ElementTree as ET
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import openpyxl

ATOL = 5.1e-10
HAN = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff]{2,4}\Z")


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def digest(data):
    return hashlib.sha256(data).hexdigest()


def require(condition, message):
    if not condition:
        raise AssertionError(message)


def same_array(a, b, message, atol=0):
    a, b = np.asarray(a), np.asarray(b)
    require(a.shape == b.shape, f"{message}: shape {a.shape} != {b.shape}")
    require(np.all(np.isfinite(a)) and np.all(np.isfinite(b)), f"{message}: nonfinite")
    require(np.allclose(a, b, rtol=0, atol=atol), f"{message}: max abs delta {np.max(np.abs(a.astype(float)-b.astype(float)))}")


def source_response(path, evidence, expected_range=None):
    b = Path(path).read_bytes()
    require(digest(b) == evidence["sha256"], f"Source SHA256 mismatch: {path}")
    require(len(b) == int(evidence.get("bytes_read", len(b))), f"Source length mismatch: {path}")
    require(evidence.get("content_encoding") in (None, "", "identity"), "Compressed range invalidates offsets")
    if expected_range is not None:
        m = re.fullmatch(r"bytes (\d+)-(\d+)/(\d+)", evidence.get("content_range", ""))
        require(m is not None and evidence["status"] == 206, "No exact HTTP 206 range evidence")
        first, last, total = map(int, m.groups())
        require((first, last) == tuple(expected_range), "Content-Range differs from requested offsets")
        require(last - first + 1 == len(b) and last < total, "Source range length or total mismatch")
    return b


def edf_header(data):
    """Own grouped fixed-width parser, separate from extractor implementation."""
    require(data[:8].strip() == b"0", "EDF version unsupported")
    text = lambda p, n: data[p:p+n].decode("ascii").strip()
    n = int(text(252, 4)); h = int(text(184, 8))
    duration = float(text(244, 8)); records = int(text(236, 8))
    require(h == 256 * (n+1) and len(data) >= h and duration > 0, "EDF header geometry invalid")
    require(text(192, 44).startswith("EDF+C"), "EDF+C continuous required")
    fields = [("label", 16, str), ("transducer", 80, str), ("unit", 8, str),
              ("pmin", 8, float), ("pmax", 8, float), ("dmin", 8, int),
              ("dmax", 8, int), ("prefilter", 80, str), ("spr", 8, int), ("reserved", 32, str)]
    channels = [dict(index=i) for i in range(n)]; p = 256
    for key, width, converter in fields:
        for i in range(n):
            channels[i][key] = converter(text(p+i*width, width))
        p += n*width
    offset = 0
    for c in channels:
        require(c["spr"] > 0, "Invalid EDF samples per record")
        c["offset"] = offset; offset += c["spr"]*2
        c["fs"] = c["spr"] / duration
    require(p == h and len({c["label"] for c in channels}) == n, "EDF labels/geometry invalid")
    return dict(header_bytes=h, duration=duration, records=records, record_bytes=offset,
                channels={c["label"]: c for c in channels}, header_sha256=digest(data[:h]))


def physical(counts, channel):
    require(channel["dmax"] > channel["dmin"] and channel["pmax"] > channel["pmin"], "Calibration invalid")
    # Standard EDF affine calibration from the independently parsed header.
    slope = (channel["pmax"]-channel["pmin"])/(channel["dmax"]-channel["dmin"])
    return (counts.astype(np.float64)-channel["dmin"])*slope + channel["pmin"]


def record_signal(chunk, header, channel, first, last):
    require(len(chunk) == (last-first+1)*header["record_bytes"], "Not complete EDF records")
    width = channel["spr"]*2
    return np.concatenate([np.frombuffer(chunk, dtype="<i2", count=channel["spr"],
                                       offset=k*header["record_bytes"]+channel["offset"])
                           for k in range(last-first+1)])


def tal_times(chunk, header, first, last):
    annotation = header["channels"].get("EDF Annotations")
    require(annotation is not None, "No EDF timekeeping signal")
    out = []
    for k in range(last-first+1):
        p = k*header["record_bytes"] + annotation["offset"]
        payload = chunk[p:p+annotation["spr"]*2]
        times = []
        for record in payload.split(b"\0"):
            m = re.fullmatch(rb"([+-][0-9.]+)(?:\x15[0-9.]+)?\x14\x14", record)
            if m:
                times.append(float(m.group(1)))
        require(len(times) == 1, "Missing/ambiguous actual timekeeper TAL")
        expected = (first+k)*header["duration"]
        require(abs(times[0]-expected) < 1e-7, "EDF TAL discontinuity or wrong native sample positioning")
        out.append(times[0])
    return out


def independent_fif(source_dir):
    ix = read_json(source_dir/"fif-tag-index.json")
    payloads = {}
    for t in ix:
        if "payload_file" in t:
            b = (source_dir/t["payload_file"]).read_bytes()
            require(len(b) == t["bytes"] and digest(b) == t["sha256"], "FIFF payload length/hash mismatch")
            payloads[(t["kind"], tuple(t["block_stack"]))] = b
    def one(kind, block=None):
        selected = [v for (k, stack), v in payloads.items() if k == kind and (block is None or block in stack)]
        require(len(selected) == 1, f"FIFF tag {kind} ambiguous or missing")
        return selected[0]
    fs = struct.unpack(">f", one(201))[0]
    first = struct.unpack(">i", one(208))[0]; last = struct.unpack(">i", one(209))[0]
    selection = np.frombuffer(one(3800), dtype=">i4").astype(int)
    events = np.frombuffer(one(3561), dtype=">i4").reshape(-1,3).astype(int)
    metadata = json.loads(one(206, 3811).decode("utf-8"))
    require(fs == 500 and (first, last) == (2500,4150), "FIFF epoch time layout differs")
    require(len(selection) == len(events) == len(metadata), "FIFF retained selection/events/metadata counts differ")
    require(np.all(np.diff(selection)>0), "FIFF selections not strictly increasing")
    workbook = openpyxl.load_workbook(source_dir/"stimuli.xlsx", read_only=True, data_only=True)
    sheet = workbook.active
    require(sheet["A1"].value == "句子", "Unexpected stimulus workbook header")
    stimuli = [row[0] for row in sheet.iter_rows(min_row=2,max_col=1,values_only=True)]
    workbook.close()
    for epoch, original in enumerate(selection):
        require(0 <= original < len(stimuli), "FIFF retained index out of XLSX bounds")
        require(metadata[epoch]["Word"] == stimuli[original], "FIFF Word is not original XLSX A row")
    return dict(fs=fs,first=first,last=last,selection=selection,events=events,metadata=metadata,stimuli=stimuli)


def audit_catalogue(root):
    cn = read_json(root/"catalog/chinese-trials.json"); jp = read_json(root/"catalog/japanese-trials.json")
    cn_trials = cn["trials"] if isinstance(cn, dict) else cn
    require(len({v["trial_id"] for v in cn_trials}) == len(cn_trials), "Chinese trial IDs duplicated")
    require(len({v["trial_id"] for v in jp}) == len(jp), "Japanese trial IDs duplicated")
    cn_runs = {}
    for t in cn_trials:
        if t["run"] not in cn_runs:
            cn_runs[t["run"]] = independent_fif(root/t["source_evidence_dir"])
        f = cn_runs[t["run"]]; epoch = t["retained_epoch_zero"]; original = t["original_trial_zero"]
        require(f["selection"][epoch] == original and t["excel_row_one_based"] == original+2, "CN original/retained indices disagree")
        require(t["text"] == f["metadata"][epoch]["Word"] == f["stimuli"][original], "CN source text disagreement")
        same_array(t["official_event"], f["events"][epoch], "CN official event")
        require(t["predicted_trial_native_sample"] == 2*f["events"][epoch,0], "CN native event prediction")
        require(not t["source_identity"]["source_digest_independently_verified"], "Partial EDF bytes must not claim whole-file hash verification")
    jp_recordings = {}
    jp_summary=read_json(root/"catalog/japanese-summary.json")
    for recording in jp_summary["recordings"]:
        for source in recording["sources"].values():
            b=(root/source["metadata_path"]).read_bytes()
            actual=hashlib.sha1(b"blob "+str(len(b)).encode()+b"\0"+b).hexdigest()
            require(actual==source["git_blob_sha1"],"JP metadata/pointer Git blob identity differs from pinned source tree")
    for t in jp:
        recording = t["recording_id"]
        if recording not in jp_recordings:
            directory = root/t["recording_source_directory"]
            lines = (directory/"events.tsv").read_text(encoding="utf-8-sig").splitlines()
            rows = list(csv.DictReader(lines, delimiter="\t"))
            metadata = read_json(directory/"eeg.json")
            channels = list(csv.DictReader((directory/"channels.tsv").read_text(encoding="utf-8-sig").splitlines(),delimiter="\t"))
            require(metadata["SamplingFrequency"] == 1200, "JP BIDS sampling frequency")
            require(metadata.get("EEGReference") == "FCz", "JP reference differs from documented FCz")
            eeg = [r for r in channels if r["type"] == "EEG"]
            require(len(eeg) == 128 and all(r["units"] in ("µV","uV") for r in eeg), "JP EEG channels/units")
            jp_recordings[recording] = dict(lines=lines, rows=rows, metadata=metadata)
        r = jp_recordings[recording]; lineno = t["source_event_line_number"]
        row = r["rows"][lineno-2]
        require(r["lines"][lineno-1] == t["source_event_raw"], "JP source raw event line")
        require(row["trial_type"] == "covert" and int(row["sample"]) == t["sample"] and row["value"] == t["text"], "JP event trial/sample/text")
        require(abs(float(row["onset"])-t["sample"]/1200) < 5.1e-5, "JP rounded onset inconsistent with exact sample")
        require(t["asr_label_verified_by_listening"] is False, "JP source ASR label must retain unlistened status")
    return dict(chinese_trials=len(cn_trials),chinese_runs=len(cn_runs),japanese_trials=len(jp),japanese_recordings=len(jp_recordings),
                catalogue_source_verification="all retained XLSX/FIFF mappings and all Japanese event rows independently checked",
                whole_EDF_FIF_hash_verified=False), cn_trials, jp


def audit_pairs(root, cn, jp):
    sys.path.insert(0,str(root/"deps"))
    import jieba
    from sudachipy import dictionary, tokenizer
    jieba.setLogLevel(40)
    ja = dictionary.Dictionary().tokenizer()
    cases = read_json(root/"catalog/pairing/cases.json")
    fixed=read_json(root/"catalog/pairing/source-hash-manifest.json")
    for source in fixed["files"]:
        b=(root/source["path"]).read_bytes()
        require(len(b)==source["bytes"] and digest(b)==source["sha256"],"Fixed pairing source/artifact hash changed")
    identities=[{"case_id":c["case_id"],"word":c["word"],"chinese_trial_id":c["chinese"]["trial_id"],"japanese_trial_id":c["japanese"]["trial_id"]} for c in cases]
    b=json.dumps(identities,ensure_ascii=False,sort_keys=True,separators=(",",":")).encode()
    require(digest(b)==fixed["case_identity_sequence_sha256"],"Predeclared metadata-only case identity sequence changed")
    cn_lookup = {t["trial_id"]:t for t in cn}; jp_lookup = {t["trial_id"]:t for t in jp}
    for field in ("word","case_id"):
        require(len({c[field] for c in cases}) == len(cases), f"Repeated pair {field}")
    for lang in ("chinese","japanese"):
        require(len({c[lang]["trial_id"] for c in cases}) == len(cases), f"Repeated source trial in {lang} pairing")
    for c in cases:
        word = c["word"]; require(HAN.fullmatch(word), "Paired term is not a complete 2–4 Hanzi word")
        for lang,lookup in (("chinese",cn_lookup),("japanese",jp_lookup)):
            trial = c[lang]; src=lookup[trial["trial_id"]]
            require(src["text"] == trial["text"], "Pair text differs from source catalogue")
            text=trial["text"]
            if lang=="chinese":
                matches = {(surface,a,b) for surface,a,b in jieba.tokenize(text,HMM=False)}
            else:
                matches = {(m.surface(),m.begin(),m.end()) for m in ja.tokenize(text,tokenizer.Tokenizer.SplitMode.C)
                           if m.part_of_speech()[0] in {"名詞","形状詞","副詞"}}
            require(any(s==word for s,a,b in matches), f"{c['case_id']} {word}: source only substring, not independent whole token in {lang}")
            for occurrence in trial["lexical_occurrences"]:
                if occurrence["word"] == word:
                    require((word,occurrence["start"],occurrence["end"]) in matches, "Saved word boundary differs from independent tokenizer")
        require(c["semantic_equivalence_confirmed"] is False and c["lexical_review_status"]=="unreviewed", "Unreviewed pair falsely claims semantic equivalence")
    return dict(selected_pairs=len(cases),distinct_paired_words=len({c['word'] for c in cases}),
                unique_chinese_trials=len(cases),unique_japanese_trials=len(cases),
                whole_token_rule="independently reproduced jieba HMM=False and Sudachi core C boundaries; no substring/character conversion"),cases


def audit_lexicon(root):
    path = root/"lexicon/selected-1000.json"
    if not path.exists():
        return dict(status="pending")
    chosen=read_json(path);words={r["word"] for r in chosen}
    require(len(chosen)==len(words)==1000, "Dictionary selected entries are not 1000 distinct words")
    cn_sources = {}
    with gzip.open(root/"lexicon/sources/cedict.txt.gz","rt",encoding="utf-8") as stream:
        for i,line in enumerate(stream,1):
            cn_sources[i] = line.rstrip("\r\n")
    requested = {e["source_entry_id"] for row in chosen for e in row["japanese_entries"]}
    japanese = {}
    with gzip.open(root/"lexicon/sources/JMdict_e.gz","rb") as stream:
        for event,node in ET.iterparse(stream,events=("end",)):
            if node.tag!="entry":
                continue
            entryid=node.findtext("ent_seq")
            if entryid in requested:
                japanese[entryid] = node
            else:
                node.clear()
    require(requested == set(japanese), "Some JMdict source entry IDs absent")
    for row in chosen:
        word=row["word"]
        require(HAN.fullmatch(word), "Dictionary term is not 2–4 actual Hanzi")
        require(row["semantic_review_status"]=="not_manually_reviewed_orthographic_match_only", "Dictionary semantic equivalence claim unsupported")
        require(row["eeg_evidence_status"]=="dictionary_record_no_eeg_claim", "Dictionary entries mislabeled EEG evidence")
        for entry in row["chinese_entries"]:
            source = cn_sources[entry["source_line_number"]]
            require(source==entry["source_raw_line"], "CEDICT source line differs")
            match=re.fullmatch(r"(\S+) (\S+) \[([^]]+)\] /(.+)/",source)
            require(match and word in match.groups()[:2], "CEDICT only substring rather than complete headword")
            require(entry["pinyin_numeric"]==match.group(3), "CEDICT pinyin differs from source")
            require(entry["english_glosses"]==match.group(4).split("/"), "CEDICT glosses differ")
        for entry in row["japanese_entries"]:
            source=japanese[entry["source_entry_id"]]
            require(word in [k.findtext("keb") for k in source.findall("k_ele")], "JMdict only substring rather than complete headword")
            for reading in entry["readings"]:
                found=[r for r in source.findall("r_ele") if r.findtext("reb")==reading["kana"]]
                require(found, "JMdict kana source absent")
                require(any(not r.findall("re_restr") or word in [v.text for v in r.findall("re_restr")] for r in found), "JMdict reading is restricted to a different headword")
            senses=source.findall("sense")
            for sense in entry["senses"]:
                raw=senses[sense["source_sense_number"]-1]
                restricted=[r.text for r in raw.findall("stagk")]
                require(not restricted or word in restricted,"JMdict sense restricted to a different word")
                glosses=[g.text for g in raw.findall("gloss") if g.get("{http://www.w3.org/XML/1998/namespace}lang","eng")=="eng"]
                require(sense["english_glosses"]==glosses, "JMdict original glosses differ")
    summary=read_json(root/"lexicon/summary.json")
    for filename,sha in summary["source_hashes"].items():
        require(digest((root/"lexicon/sources"/filename).read_bytes())==sha,"Dictionary compressed source hash mismatch")
    return dict(status="passed",selected_dictionary_words=len(words),chinese_original_source_lines_checked=sum(len(r['chinese_entries']) for r in chosen),
                japanese_original_entries_checked=len(japanese),semantic_equivalence_confirmed=False,eeg_claim=False)


def csv_check(path, values, labels, fs):
    with Path(path).open(encoding="utf-8-sig",newline="") as stream:
        reader=csv.reader(stream);header=next(reader);rows=np.asarray([[float(v) for v in row] for row in reader])
    require(header==["time_s"]+[f"{l}_uV" for l in labels], "CSV columns differ")
    same_array(rows[:,0],np.arange(len(values))/fs,"CSV native times",ATOL)
    same_array(rows[:,1:],values,"CSV calibrated µV values",ATOL)
    return int(values.size)


def audit_text_examples(root,cn,jp):
    path=root/"text-examples/selected-1000-examples.json"
    if not path.exists():
        return {"status":"pending"}
    sys.path.insert(0,str(root/"deps"));import jieba
    from sudachipy import dictionary,tokenizer
    ja=dictionary.Dictionary().tokenizer()
    chosen=read_json(root/"lexicon/selected-1000.json");words={r["word"] for r in chosen}
    raw=read_json(path)
    portal_path=root/"text-examples/selected-examples.json"
    portal=read_json(portal_path) if portal_path.exists() else None
    datasets=[("Tatoeba-only",raw)]+([("portal",portal)] if portal is not None else [])
    archives={};cn_ids={r["trial_id"]:r for r in cn};jp_ids={r["trial_id"]:r for r in jp}
    for source in read_json(root/"text-examples/source/download-manifest.json"):
        b=(root/"text-examples"/source["path"]).read_bytes()
        require(len(b)==source["bytes"] and digest(b)==source["sha256"],"Tatoeba source archive/page hash mismatch")
    extra_sources=root/'text-examples/source/additional-source-manifest.json'
    if extra_sources.exists():
        for source in read_json(extra_sources):
            b=(root/'text-examples'/source['path']).read_bytes()
            actual=hashlib.sha1(b'blob '+str(len(b)).encode()+b'\0'+b).hexdigest()
            require(digest(b)==source['sha256'] and actual==source['git_blob_sha1'],'Supplemental source provenance hash mismatch')
            require(json.loads(b)['License']==source['license']=='CC0','Supplemental EEG label source license mismatch')
    for label,rows in datasets:
        require(len(rows)==1000 and {r['word'] for r in rows}==words,f"{label} word set is not final 1000-word dictionary inventory")
        for row in rows:
            for lang in ("chinese","japanese"):
                e=row.get(lang)
                if e and e.get("source_type","Tatoeba")=="Tatoeba":
                    archives.setdefault(e["export_archive"],{})[e["export_line_one_based"]]=None
    for archive,needed in archives.items():
        with bz2.open(root/"text-examples"/archive,"rt",encoding="utf-8") as stream:
            for i,line in enumerate(stream,1):
                if i in needed:
                    needed[i]=line.rstrip("\r\n")
        require(all(v is not None for v in needed.values()),"Some Tatoeba selected source lines not found in actual archive")
    report={"status":"passed","distinct_dictionary_words":1000,"sets":{}}
    for label,rows in datasets:
        counts=Counter();tatoeba_checked=0;eeg_checked=0
        for row in rows:
            require(row["translation_pair_verified"] is False and row["meaning_equivalence_reviewed"] is False,"Independent text examples falsely claim translation/meaning match")
            actual_coverage="both" if row.get("chinese") and row.get("japanese") else "chinese_only" if row.get("chinese") else "japanese_only" if row.get("japanese") else "neither"
            # Source builder calls the empty state 'none' or 'missing_both'.
            if actual_coverage!="neither":
                require(row["coverage"]==actual_coverage,f"{label} coverage field disagrees with actual populated text sides")
            counts[actual_coverage]+=1
            word=row['word']
            for lang in ("chinese","japanese"):
                e=row.get(lang)
                if e is None:
                    continue
                if e.get("source_type","Tatoeba")=="Tatoeba":
                    original=archives[e["export_archive"]][e["export_line_one_based"]]
                    require(original==e["source_raw_tsv"],"Tatoeba quote/source raw line mismatch")
                    fields=original.split("\t")
                    require(len(fields)==6 and int(fields[0])==e["sentence_id"] and fields[2]==e["text"] and fields[3]==e["attributed_username"],"Tatoeba sentence ID/text/current-owner attribution differs")
                    require(fields[4]==e["date_added_raw"] and fields[5]==e["date_modified_raw"],"Tatoeba original dates differ")
                    require(e["text_modified"] is False and e["human_language_quality_reviewed"] is False,"Tatoeba source review/modification claim unsupported")
                    tatoeba_checked+=1
                else:
                    require(e["source_type"]=="EEG_trial_label","Unexpected example source type")
                    lookup=cn_ids if lang=="chinese" else jp_ids
                    source=lookup[e["trial_id"]]
                    require(e['text']==source['text'],"Supplemented EEG label text differs from actual source trial")
                    if lang=="japanese":
                        require(e["label_is_asr"] is True and e["asr_label_verified_by_listening"] is False,"JP supplementary ASR provenance lost")
                        require(e["source_raw"]==source["source_event_raw"],"JP supplemented EEG original event differs")
                    eeg_checked+=1
                text=e["text"]
                if lang=="chinese":
                    tokens={(s,a,b) for s,a,b in jieba.tokenize(text,HMM=False)}
                else:
                    tokens={(m.surface(),m.begin(),m.end()) for m in ja.tokenize(text,tokenizer.Tokenizer.SplitMode.C)}
                match=e["token_match"]
                require((word,match["start_char"],match["end_char"]) in tokens and match['surface']==word,"Text example is a substring or stale token boundary")
        report["sets"][label]={"actual_coverage":dict(counts),"original_Tatoeba_text_records_checked":tatoeba_checked,"actual_EEG_labels_checked":eeg_checked}
    return report


def write_eeg_inventory(root,out,cases,report):
    states={r['case_id']:r for r in report['details']}
    fields=['case_id','word','chinese_trial_id','japanese_trial_id','chinese_audit_status','japanese_audit_status','both_eeg_independently_verified']
    for filename,only_verified in [('all-372-eeg-audit-status.csv',False),('verified-eeg-pairs.csv',True)]:
        with (out/filename).open('w',encoding='utf-8-sig',newline='') as stream:
            writer=csv.DictWriter(stream,fieldnames=fields);writer.writeheader()
            for c in cases:
                state=states[c['case_id']];both=all(state[l]['status']=='passed' for l in ('chinese','japanese'))
                if only_verified and not both:
                    continue
                writer.writerow(dict(case_id=c['case_id'],word=c['word'],chinese_trial_id=c['chinese']['trial_id'],japanese_trial_id=c['japanese']['trial_id'],
                                     chinese_audit_status=state['chinese']['status'],japanese_audit_status=state['japanese']['status'],both_eeg_independently_verified=both))


def metadata_file(directory, name):
    path=directory/name
    return read_json(path) if path.exists() else None


def main():
    parser=argparse.ArgumentParser();parser.add_argument("--root",type=Path,default=Path(__file__).resolve().parents[1])
    parser.add_argument("--complete",action="store_true",help="Require every selected EEG case and final 1000-entry lexicon")
    args=parser.parse_args();root=args.root.resolve();out=root/"audit";out.mkdir(exist_ok=True)
    report={"audit_schema_version":1,"audited_at_utc":datetime.now(timezone.utc).isoformat(),"independent_implementation":True,
            "imports_extractor_or_pairing":False,"absolute_csv_tolerance_uV":ATOL,"whole_source_EDF_FIF_hash_verified":False,
            "requested_distinct_words":1000,"errors":[],"status":"in_progress"}
    try:
        report["catalogue"],cn,jp=audit_catalogue(root)
        report["pairing"],cases=audit_pairs(root,cn,jp)
        report["dictionary"]=audit_lexicon(root)
        report["text_examples"]=audit_text_examples(root,cn,jp)
        if args.complete:
            require(report["dictionary"].get("status")=="passed","Final dictionary missing")
        report["eeg"] = audit_eeg(root,cases,args.complete)
        require(not report["eeg"]["failures"],f"EEG independent audit failures: {report['eeg']['failures'][:5]}")
        if args.complete:
            require(not report["eeg"]["pending"],f"Final EEG evidence still missing for {len(report['eeg']['pending'])} excerpts")
        selected_dictionary_words={r['word'] for r in read_json(root/'lexicon/selected-1000.json')}
        complete_caseids={r['case_id'] for r in report['eeg']['details'] if all(r[l]['status']=='passed' for l in ('chinese','japanese'))}
        report['evidence_counts']={
            'distinct_dictionary_words':len(selected_dictionary_words),
            'metadata_paired_distinct_words':len(cases),
            'metadata_pairs_in_dictionary':sum(c['word'] in selected_dictionary_words for c in cases),
            'verified_EEG_distinct_word_pairs':len(complete_caseids),
            'verified_EEG_pairs_in_dictionary':sum(c['case_id'] in complete_caseids and c['word'] in selected_dictionary_words for c in cases),
            'metadata_supplement_words_without_dual_dictionary_entries':[c['word'] for c in cases if c['word'] not in selected_dictionary_words],
            'dictionary_records_are_not_EEG_evidence':True,
        }
        write_eeg_inventory(root,out,cases,report['eeg'])
        report["status"]="passed" if args.complete else "partial_passed"
    except Exception as exc:
        report["status"]="failed";report["errors"].append({"type":type(exc).__name__,"message":str(exc),"traceback":traceback.format_exc()})
    (out/"corpus-audit.json").write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    print(json.dumps({k:report[k] for k in ("status","catalogue","pairing","dictionary","eeg","errors") if k in report},ensure_ascii=False),flush=True)
    return 1 if report["status"]=="failed" else 0


def audit_japanese(root,case):
    directory=root/"eeg/japanese"/case["case_id"]
    manifest=read_json(directory/"japanese-extraction.json")
    selected=case["japanese"]
    require(manifest["trial_id"]==selected["trial_id"] and manifest["word"]==case["word"],"Japanese excerpt selection mismatch")
    require(manifest["event_original_line"]==selected["source_event_raw"] and manifest["source_event_line_number"]==selected["source_event_line_number"],"JP extracted event line mismatch")
    require(manifest["exact_task_onset_sample"]==selected["sample"],"JP extract did not use exact authoritative sample")
    require(manifest["whole_edf_downloaded_or_full_file_hashed"] is False,"JP partial source masquerades as whole source hash")
    require(manifest["reference_metadata"]=="FCz" and manifest["native_sampling_hz"]==1200,"JP FS/reference mismatch")
    headerbytes=source_response(root/manifest["header_source_file"],manifest["source_http"]["header"],(0,65535))
    header=edf_header(headerbytes)
    require(manifest["source_http"]["header"]["source_url"]==selected["edf_url"] and manifest["source_http"]["excerpt"]["source_url"]==selected["edf_url"],"JP range evidence belongs to another source recording")
    pointer=(root/selected["recording_source_directory"]/"edf.annex-pointer.txt").read_text().strip()
    annex=re.search(r"SHA256E-s(\d+)--([0-9a-f]{64})\.edf",pointer)
    require(annex is not None,"JP source pointer is not SHA256 annex identity")
    expected_size=int(annex.group(1));expected_sha=annex.group(2)
    require(manifest["edf_expected_whole_file_size_bytes"]==expected_size and manifest["edf_expected_whole_file_sha256_from_annex_pointer"]==expected_sha,"JP advertised source identity differs from pinned annex pointer")
    require(header['header_bytes']+header['records']*header['record_bytes']==expected_size,"JP source whole-file size inconsistent with independent EDF header geometry")
    require(header["header_sha256"]==manifest["header_sha256"],"JP parsed header hash mismatch")
    first=manifest["first_record"];last=manifest["last_record"]
    byterange=(header["header_bytes"]+first*header["record_bytes"],header["header_bytes"]+(last+1)*header["record_bytes"]-1)
    require(byterange==(manifest["source_range_start_byte"],manifest["source_range_end_byte"]),"JP source byte range positioning")
    chunk=source_response(directory/"source-record-range.bin",manifest["source_http"]["excerpt"],byterange)
    times=tal_times(chunk,header,first,last)
    same_array(times,manifest["EDF_C_record_timekeepers_seconds"],"JP saved TALs")
    sample=selected["sample"];points=3600
    labels=[f"EEG{i:03d}" for i in range(1,129)]
    counts=[];calibrated=[]
    for label in labels:
        channel=header["channels"][label]
        require(channel["fs"]==1200 and channel["unit"] in ("uV","µV"),"JP native FS/units invalid")
        offset=sample-first*channel["spr"]
        values=record_signal(chunk,header,channel,first,last)[offset:offset+points]
        require(len(values)==points,"JP slice short")
        counts.append(values);calibrated.append(physical(values,channel))
    counts=np.asarray(counts);calibrated=np.asarray(calibrated)
    with np.load(directory/"japanese-all128-int16.npz",allow_pickle=False) as npz:
        require(npz["raw_int16"].dtype==np.dtype("int16"),"JP NPZ digital dtype")
        same_array(npz["raw_int16"],counts,"JP all128 raw counts")
        require(list(npz["channel_labels"])==labels,"JP NPZ channel labels")
        same_array(npz["absolute_sample_indices"],np.arange(sample,sample+points),"JP NPZ absolute samples")
        same_array(npz["time_relative_s"],np.arange(points)/1200,"JP NPZ relative times")
        require(npz["header_sha256"].item()==header["header_sha256"],"JP NPZ EDF header identity")
        gains=[(header['channels'][l]['pmax']-header['channels'][l]['pmin'])/(header['channels'][l]['dmax']-header['channels'][l]['dmin']) for l in labels]
        same_array(npz["gain_uV_per_count"],gains,"JP NPZ EDF gains")
        for key,field in [("physical_min","pmin"),("physical_max","pmax"),("digital_min","dmin"),("digital_max","dmax")]:
            same_array(npz[key],[header['channels'][l][field] for l in labels],f"JP NPZ {key}")
    csvvalues=csv_check(directory/"japanese-raw.csv",calibrated[[0,63,127],:].T,["EEG001","EEG064","EEG128"],1200)
    for filename,evidence in manifest["files"].items():
        data=(directory/filename).read_bytes()
        require(len(data)==evidence["bytes"] and digest(data)==evidence["sha256"],"JP derived file hash mismatch")
    return {"case_id":case["case_id"],"word":case["word"],"status":"passed","native_integer_values_checked":int(counts.size),
            "csv_physical_values_checked":csvvalues,"native_points":points,"channels_checked":128,"TAL_records_checked":len(times)}


def audit_chinese(root,case):
    directory=root/"eeg/chinese"/case["case_id"]
    manifest=read_json(directory/"chinese-extraction.json");selected=case["chinese"]
    require(manifest["trial_id"]==selected["trial_id"] and manifest["word"]==case["word"],"CN excerpt selection mismatch")
    require(manifest["whole_EDF_hash_independently_verified"] is False,"CN partial source masquerades as whole-file hash")
    require(manifest["no_added_filter_baseline_normalization_average_reference_resampling"] is True,"CN data transformation policy changed")
    original=manifest["selected_source_trial"]
    for k in ("trial_id","run","text","original_trial_zero","retained_epoch_zero","excel_row_one_based","official_event"):
        require(original[k]==selected[k],f"CN selected original {k} differs")
    header=edf_header((root/selected["source_evidence_dir"]/"edf-header.bin").read_bytes())
    require(header["duration"]==0.2,"CN native record duration unexpected")
    acquisition=read_json(directory/"source-acquisition-manifest.json")
    def range_bytes(info,path):
        matches=[e for e in acquisition if e["byte_start"]==info["byte_start"] and e["byte_end_inclusive"]==info["byte_end_inclusive"]]
        require(len(matches)==1,"CN actual source HTTP range missing/ambiguous")
        e=matches[0]
        require(e["url"]==selected["source_url"] and e["source_size_advertised"]==selected["source_identity"]["source_size"],"CN HTTP range belongs to another source recording")
        require(e["whole_source_hash_verified"] is False,"CN Range falsely claims whole-file verification")
        evidence=dict(e,status=e["response_status"],bytes_read=e["bytes"])
        return source_response(path,evidence,(info["byte_start"],info["byte_end_inclusive"]))
    trigger=header["channels"]["Trigger"];search_start=manifest["actual_trigger_search_start_sample"]
    require(trigger["fs"]==1000 and (trigger["pmin"],trigger["pmax"],trigger["dmin"],trigger["dmax"])==(65280,65380,-32768,32767),"CN Trigger calibration not canonical")
    trigger_arrays=[]
    for r in manifest["trigger_ranges"]:
        b=range_bytes(r,directory/"source-evidence"/r["file"])
        within=r["first_native_sample"]-r["record_zero"]*trigger["spr"]
        require(r["byte_start"]==header["header_bytes"]+r["record_zero"]*header["record_bytes"]+trigger["offset"]+within*2,"CN Trigger byte positioning")
        require(digest(b)==r["sha256"] and len(b)==r["samples"]*2,"CN Trigger bytes hash/count")
        trigger_arrays.append(np.frombuffer(b,dtype="<i2"))
    triggercounts=np.concatenate(trigger_arrays);codes=physical(triggercounts,trigger)
    same_array(triggercounts,manifest["actual_trigger_search_native_int16"],"CN actual Trigger counts")
    same_array(codes,manifest["actual_trigger_search_physical_codes"],"CN calibrated Trigger physical codes")
    target=int(selected["official_event"][2])
    candidates=np.where((codes[1:]==target)&(codes[:-1]!=target))[0]+1+search_start
    near=[int(v) for v in candidates if abs(v-2*selected["official_event"][0])<=1]
    require(len(near)==1,"CN authentic calibrated native Trigger edge missing/ambiguous")
    trigger_sample=near[0]
    require(manifest["actual_trial_trigger_sample_1000hz"]==trigger_sample,"CN actual trigger sample inconsistent")
    require(manifest["native_trigger_verified"] is True and abs(trigger_sample-2*selected["official_event"][0])<=1,"CN event downsampling tolerance")
    start=trigger_sample+5000
    require(manifest["imagery_start_sample"]==start and manifest["samples"]==3000,"CN imagery start/count not exact")
    info=manifest["imagery_full_record_excerpt"];first=info["first_record_zero"];last=info["last_record_zero"]
    require(info["byte_start"]==header["header_bytes"]+first*header["record_bytes"] and info["byte_end_inclusive"]==header["header_bytes"]+(last+1)*header["record_bytes"]-1,"CN full record source positioning")
    chunk=range_bytes(info,directory/info["file"])
    require(digest(chunk)==info["sha256"] and info["whole_EDF_downloaded"] is False,"CN excerpt hash/full-source label")
    times=tal_times(chunk,header,first,last)
    saved=manifest["record_timekeeping"]["actual_timekeeping_TALs_verified"]
    same_array([v["actual_TAL_onset_s"] for v in saved],times,"CN saved actual TALs")
    for i,t in enumerate(saved):
        c=header["channels"]["EDF Annotations"];offset=i*header['record_bytes']+c['offset']
        require(t['record_zero']==first+i and t['excerpt_byte_offset']==offset,"CN saved TAL record positioning")
        require(digest(chunk[offset:offset+c['spr']*2])==t['sha256'],"CN saved timekeeping annotation hash")
    labels=["Fz","Cz","C3","C4"];counts=[];values=[]
    for label in labels:
        c=header["channels"][label]
        require(c["fs"]==1000 and c["unit"] in ("uV","µV"),"CN native FS/units")
        offset=start-first*c["spr"]
        raw=record_signal(chunk,header,c,first,last)[offset:offset+3000]
        require(len(raw)==3000,"CN imagery sample slice short")
        counts.append(raw);values.append(physical(raw,c))
        for r in manifest["channels"][label]["ranges"]:
            p=r["excerpt_byte_offset"];b=chunk[p:p+r["samples"]*2]
            require(digest(b)==r["sha256"] and r["byte_start"]==info["byte_start"]+p,"CN source channel range hash/location")
            within=r["first_native_sample"]-r["record_zero"]*c["spr"]
            require(r["byte_start"]==header["header_bytes"]+r["record_zero"]*header["record_bytes"]+c["offset"]+within*2,"CN native sample/channel byte mapping")
    counts=np.asarray(counts).T;values=np.asarray(values).T
    with np.load(directory/"native-counts.npz",allow_pickle=False) as npz:
        require(npz["native_counts"].dtype==np.dtype("int16"),"CN NPZ digital dtype")
        same_array(npz["native_counts"],counts,"CN fourchannel raw counts")
        require(list(npz["channels"])==labels and npz["native_sample_start"].item()==start and npz["sampling_hz"].item()==1000,"CN NPZ labels/start/FS")
    require(digest((directory/"native-counts.npz").read_bytes())==manifest["native_counts_npz_sha256"],"CN derived NPZ hash")
    require(digest((directory/"chinese-raw.csv").read_bytes())==manifest["csv_sha256"],"CN derived CSV hash")
    csvvalues=csv_check(directory/"chinese-raw.csv",values,labels,1000)
    for item in manifest["source_catalogue_evidence_index"].values():
        b=(root/item["path"]).read_bytes()
        require(len(b)==item["bytes"] and digest(b)==item["sha256"],"CN source evidence bytes/hash drift")
    return {"case_id":case["case_id"],"word":case["word"],"status":"passed","native_integer_values_checked":int(counts.size),
            "csv_physical_values_checked":csvvalues,"native_points":3000,"channels_checked":4,"TAL_records_checked":len(times),
            "trigger_sample":trigger_sample,"trigger_prediction_delta_samples":int(trigger_sample-2*selected['official_event'][0])}


def audit_eeg(root,cases,complete):
    report={"selected_pair_count":len(cases),"fully_audited_eeg_pairs":0,"chinese_successes":0,"japanese_successes":0,
            "native_integer_values_checked":0,"csv_physical_values_checked":0,"pending":[],"failures":[],"details":[]}
    for case in cases:
        row={"case_id":case["case_id"],"word":case["word"]}
        for lang,filename,auditor in [("chinese","chinese-extraction.json",audit_chinese),("japanese","japanese-extraction.json",audit_japanese)]:
            p=root/"eeg"/lang/case["case_id"]/filename
            if not p.exists():
                row[lang]={"status":"pending"};report["pending"].append(f"{lang}/{case['case_id']}");continue
            try:
                row[lang]=auditor(root,case)
                report[f"{lang}_successes"]+=1
                report["native_integer_values_checked"]+=row[lang]["native_integer_values_checked"]
                report["csv_physical_values_checked"]+=row[lang]["csv_physical_values_checked"]
            except Exception as exc:
                row[lang]={"status":"failed","error":str(exc)}
                report["failures"].append({"language":lang,"case_id":case["case_id"],"word":case["word"],"error":str(exc)})
        if all(row[l]["status"]=="passed" for l in ("chinese","japanese")):
            report["fully_audited_eeg_pairs"]+=1
        report["details"].append(row)
    report["status"]="failed" if report["failures"] else "passed" if not report["pending"] else "partial_passed"
    return report


if __name__=="__main__":
    raise SystemExit(main())
