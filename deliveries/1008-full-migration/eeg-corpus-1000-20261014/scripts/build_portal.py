#!/usr/bin/env python3
"""Build a local, searchable viewer for 1000 distinct orthographic comparisons."""
from pathlib import Path
import json
import csv
import hashlib

ROOT=Path(__file__).resolve().parents[1]
FLAGS={
 '先生':'称谓、教师等义项与使用范围需要比较',
 '丈夫':'中文丈夫与日语健康、结实义需区分',
 '勉強':'中文勉强与日语学习义需区分',
 '手紙':'中文手纸与日语书信义需区分',
 '工夫':'时间、功夫与办法、巧思义需区分',
 '用意':'意图与准备义需区分',
 '放心':'中文安心义与日语失神、安心等义项的范围需比较',
 '皮肉':'皮肉与讽刺义需区分',
 '料理':'处理事务与烹饪义需区分',
 '老婆':'妻子与老妇义需区分',
 '得意':'满意、骄傲与擅长、熟客义需区分',
 '迷惑':'困惑与困扰他人义需区分',
 '結束':'结束、捆绑与团结义需区分',
 '人間':'人世与人、人类义需区分',
 '便宜':'便宜、便利与方便、权宜义需区分',
 '工作':'职业、劳动与制作、操作义需区分',
 '手柄':'把手与功劳义需区分',
 '用心':'用心投入与注意、防备义需区分',
 '方便':'便利与佛教方便等义项需比较',
 '得体':'举止合宜与真实身份、来历义需区分',
 '多少':'数量询问与或多或少义需区分'}

def read(path):return json.loads(path.read_text(encoding='utf-8'))
def dump(path,value):path.write_text(json.dumps(value,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')

def main():
    lex=read(ROOT/'lexicon/selected-1000.json')
    assert len(lex)==len({x['word'] for x in lex})==1000
    cases=read(ROOT/'catalog/pairing/cases.json')
    byword={c['word']:c for c in cases}
    textpath=ROOT/'text-examples/selected-examples.json'
    texts=read(textpath) if textpath.exists() else []
    if isinstance(texts,dict):texts=texts.get('examples',texts.get('groups',[]))
    textby={t['word']:t for t in texts}
    groups=[]
    for entry in lex:
        word=entry['word'];case=byword.get(word)
        eeg=None
        if case:
            ident=case['case_id']
            cn=ROOT/f'eeg/chinese/{ident}/chinese-extraction.json'
            jp=ROOT/f'eeg/japanese/{ident}/japanese-extraction.json'
            if cn.exists() and jp.exists():
                eeg={'case_id':ident,'chinese_text':case['chinese']['text'],
                     'japanese_asr_label':case['japanese']['text'],
                     'plot':f'comparisons/{ident}/comparison.png',
                     'chinese_csv':f'eeg/chinese/{ident}/chinese-raw.csv',
                     'japanese_csv':f'eeg/japanese/{ident}/japanese-raw.csv',
                     'chinese_manifest':str(cn.relative_to(ROOT)),
                     'japanese_manifest':str(jp.relative_to(ROOT)),
                     'sentence_pair_not_word_locked':True,'semantic_equivalence_confirmed':False}
        group={'group_id':entry['group_id'],'word':word,
               'dictionary_comparison':entry,
               'text_examples':textby.get(word),
               'semantic_difference_candidate':FLAGS.get(word),
               'semantic_review_status':'requires_manual_sense_and_context_review',
               'eeg':eeg}
        groups.append(group)
    extra=[c for c in cases if c['word'] not in {g['word'] for g in groups}]
    dump(ROOT/'groups-1000.json',groups)
    dump(ROOT/'eeg-supplementary-cases.json',extra)
    summary={'distinct_word_groups':len(groups),
             'dictionary_groups_with_eeg':sum(g['eeg'] is not None for g in groups),
             'dictionary_groups_with_text_record':sum(bool(g['text_examples'] and (g['text_examples'].get('chinese') or g['text_examples'].get('japanese'))) for g in groups),
             'dictionary_groups_with_both_text_examples':sum(bool(g['text_examples'] and g['text_examples'].get('chinese') and g['text_examples'].get('japanese')) for g in groups),
             'dictionary_groups_with_both_tatoeba_examples':sum(bool(g['text_examples'] and all(g['text_examples'].get(k) and g['text_examples'][k].get('source_type')=='Tatoeba' for k in ['chinese','japanese'])) for g in groups),
             'semantic_difference_candidates':sum(g['semantic_difference_candidate'] is not None for g in groups),
             'supplementary_eeg_token_groups':len(extra),
             'all_groups_are_verified_same_meaning':False,
             'source_citations':['CC-CEDICT','JMdict_e','Tatoeba','OpenNeuro ds005170 1.0.1','NEMAR on007808 1.0.0']}
    dump(ROOT/'corpus-summary.json',summary)
    with (ROOT/'groups-1000.csv').open('w',encoding='utf-8-sig',newline='') as f:
        writer=csv.writer(f)
        writer.writerow(['group_id','word','Chinese_pinyin_numeric','Japanese_kana','Chinese_dictionary_glosses','Japanese_dictionary_glosses','same_meaning_review','semantic_difference_candidate','EEG_case_id','text_examples_record'])
        for g in groups:
            e=g['dictionary_comparison']
            cn=e['chinese_entries'];jp=e['japanese_entries']
            writer.writerow([g['group_id'],g['word'],
               ' | '.join(dict.fromkeys(x['pinyin_numeric'] for x in cn)),
               ' | '.join(dict.fromkeys(r['kana'] for x in jp for r in x['readings'])),
               ' | '.join(dict.fromkeys(gl for x in cn for gl in x['english_glosses'])),
               ' | '.join(dict.fromkeys(gl for x in jp for s in x['senses'] for gl in s['english_glosses'])),
               g['semantic_review_status'],g['semantic_difference_candidate'] or '',
               g['eeg']['case_id'] if g['eeg'] else '',bool(g['text_examples'] and (g['text_examples'].get('chinese') or g['text_examples'].get('japanese')))])
    payload=json.dumps(groups,ensure_ascii=False,separators=(',',':')).replace('<','\\u003c')
    html=HTML.replace('__DATA__',payload).replace('__SUMMARY__',json.dumps(summary,ensure_ascii=False))
    (ROOT/'index.html').write_text(html,encoding='utf-8')
    print(json.dumps(summary,ensure_ascii=False))

HTML=r'''<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>1000组 · 中日文字、读音与语义对照</title>
<style>
:root{color-scheme:light;--ink:#20364a;--muted:#62788b;--line:#d7e3ed;--blue:#176f92;--orange:#bd6538}
*{box-sizing:border-box}body{margin:0;background:#f3f6fa;color:var(--ink);font-family:system-ui,'Noto Sans CJK SC',sans-serif;line-height:1.65}header{background:#203c51;color:white;padding:32px max(24px,calc((100vw - 1120px)/2)) 26px}header p{max-width:850px;color:#c9dce9;margin:8px 0}h1{margin:0;font-size:28px}main{max-width:1168px;margin:auto;padding:24px}.stats{display:flex;gap:18px;flex-wrap:wrap}.stat{background:white;min-width:165px;padding:14px 20px;border:1px solid var(--line);border-radius:10px}.stat strong{font-size:26px;display:block}.stat small{color:var(--muted)}.tools{margin:24px 0 16px;display:flex;gap:10px;flex-wrap:wrap;position:sticky;top:0;background:#f3f6fa;padding:12px 0;z-index:3}input,select,button{border:1px solid #b8ccd9;background:white;color:var(--ink);border-radius:6px;padding:10px 14px;font:inherit}input{min-width:280px;flex:1}button{cursor:pointer}button:disabled{opacity:.45;cursor:default}a{color:var(--blue)}.links{display:flex;gap:18px;flex-wrap:wrap;font-size:14px}.note{padding:14px 18px;background:#e9f0f6;border-radius:8px;font-size:14px;margin:16px 0}.results{color:var(--muted);font-size:14px}.card{padding:24px;margin-top:16px;border:1px solid var(--line);border-radius:12px;background:white}.card-head{display:flex;align-items:center;gap:15px;flex-wrap:wrap}.card h2{margin:0;font-size:30px}.id{font-size:12px;color:var(--muted)}.badge{font-size:12px;padding:3px 9px;border-radius:30px;background:#e5f3f9;color:var(--blue)}.badge.warn{background:#fff1e7;color:#964d2c}.columns{display:grid;grid-template-columns:1fr 1fr;gap:24px;margin-top:16px}.lang{font-size:13px;color:var(--muted)}.reading{font-size:20px;margin:4px 0 8px}.gloss{font-size:14px;overflow-wrap:anywhere}blockquote{border-left:3px solid var(--line);padding-left:14px;margin:12px 0 4px}.attribution{font-size:12px;color:var(--muted)}details{margin-top:14px;font-size:13px}pre{white-space:pre-wrap;overflow-wrap:anywhere;background:#f3f6fa;padding:16px;max-height:420px;overflow:auto}.eeg{border-top:1px solid var(--line);padding-top:16px;margin-top:18px;font-size:14px}.eeg img{display:block;width:100%;height:auto;margin:14px 0}.pagination{display:flex;gap:12px;align-items:center;justify-content:center;padding:26px}footer{color:var(--muted);font-size:13px;padding:22px 0;border-top:1px solid var(--line)}@media(max-width:700px){h1{font-size:22px}.columns{grid-template-columns:1fr;gap:12px}header{padding:25px 20px}main{padding:16px}.card{padding:18px}.tools{position:static}input{min-width:180px}}
</style></head><body><header><h1>1000 组中日文字、读音与语义对照</h1><p>每个不同词形一组。比较中文汉字与拼音、日语汉字与假名读音，保留双方原始释义、真实句例及可用的 EEG 语料。</p></header><main>
<div class="stats"><div class="stat"><strong>1000</strong><small>不同完整同形词</small></div><div class="stat"><strong id="eeg-count"></strong><small>词库内真实 EEG 对照</small></div><div class="stat"><strong id="text-count"></strong><small>词库内文本例句记录</small></div><div class="stat"><strong>2–4 字</strong><small>完整词条，原字形精确匹配</small></div></div>
<div class="note">同形词可能同义、多义或异义，尚需逐项审阅。拼音和假名来自词典，不是 EEG 中测得的发音。真实 EEG 比较来自不同实验的整句任务窗口，不能据此判断语言或文字系统效应。</div>
<div class="links"><a href="groups-1000.csv" download>下载总表 CSV</a><a href="groups-1000.json" download>下载完整资料 JSON</a><a href="README.md">来源与使用说明</a><a href="lexicon/LICENSE-ATTRIBUTION.txt">词典署名和许可</a><a href="text-examples/README.md">例句来源</a></div>
<p class="results">查看 EEG 图表和 CSV：请按<a href="downloads/README.md">下载说明</a>取得波形分包，解压到本页所在目录。</p>
<div class="tools"><input id="query" type="search" placeholder="查找词形、拼音、假名或英文释义" aria-label="查找"><select id="filter" aria-label="筛选"><option value="all">全部 1000 词</option><option value="eeg">有真实 EEG</option><option value="text">有文本例句记录</option><option value="difference">同形异义待审候选</option></select><select id="size" aria-label="每页条数"><option>20</option><option>50</option><option>100</option></select></div>
<div class="results" id="result-count" aria-live="polite"></div><div id="cards"></div><div class="pagination"><button id="prev">上一页</button><span id="page"></span><button id="next">下一页</button></div>
<footer>词典资料：CC-CEDICT / MDBG；JMdict / Electronic Dictionary Research and Development Group，CC BY-SA 4.0。Tatoeba 例句保留署名账户、句 ID 与来源链接，CC BY 2.0 FR。独立保存各来源许可和采集日期。字形相同不等于词义相同，也不等于两句话互为翻译。</footer></main>
<script>const DATA=__DATA__;const SUMMARY=__SUMMARY__;
const $=id=>document.getElementById(id),esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
let page=0;const uniq=x=>[...new Set(x)];
const hasText=g=>{const t=g.text_examples||{};return Boolean(t.chinese||t.japanese||t.cmn||t.zh||t.jpn||t.ja)};
function sentence(s){if(!s)return '';const text=s.text||s.sentence||s.sentence_text||'';const id=s.sentence_id||s.id;const author=s.username||s.attributed_username||s.author||s.owner||'';const url=s.url||s.sentence_url||s.source_url||(id?'https://tatoeba.org/en/sentences/show/'+id:'');if(s.source_type&&s.source_type!=='Tatoeba'&&s.source_type!=='tatoeba')return '<blockquote>'+esc(text)+'</blockquote><div class="attribution">'+esc(s.source_type)+' · 源试次标签 · '+(s.label_is_asr?'作者 ASR，未听音复核 · ':'')+'<a href="'+esc(url)+'">来源</a></div>';return '<blockquote>'+esc(text)+'</blockquote><div class="attribution">Tatoeba · '+esc(author)+' · <a href="'+esc(url)+'">句 '+esc(id)+'</a> · CC BY 2.0 FR</div>';}
function card(g){const e=g.dictionary_comparison,cn=e.chinese_entries,jp=e.japanese_entries;const readings=uniq(jp.flatMap(x=>x.readings.map(r=>r.kana)));const pinyin=uniq(cn.map(x=>x.pinyin_numeric));const cg=uniq(cn.flatMap(x=>x.english_glosses)),jg=uniq(jp.flatMap(x=>x.senses.flatMap(s=>s.english_glosses)));const texts=g.text_examples||{};const zh=texts.chinese||texts.cmn||texts.zh,ja=texts.japanese||texts.jpn||texts.ja;
let h='<article class="card"><div class="card-head"><h2>'+esc(g.word)+'</h2><span class="id">'+esc(g.group_id)+'</span><span class="badge">词典对照</span>'+(g.eeg?'<span class="badge">真实 EEG</span>':'')+(g.semantic_difference_candidate?'<span class="badge warn">同形异义候选</span>':'')+'</div><div class="columns"><div><div class="lang">中文 · 拼音</div><div class="reading">'+esc(pinyin.join(' / '))+'</div><div class="gloss">'+esc(cg.join('；'))+'</div>'+sentence(zh)+'<div class="attribution">CC-CEDICT · 原始行 '+esc(cn.map(x=>x.source_line_number).join(', '))+'</div></div><div><div class="lang">日语 · 假名读音</div><div class="reading">'+esc(readings.join(' / '))+'</div><div class="gloss">'+esc(jg.join('；'))+'</div>'+sentence(ja)+'<div class="attribution">JMdict · 词条 '+esc(jp.map(x=>x.source_entry_id).join(', '))+'</div></div></div>';
if(g.semantic_difference_candidate)h+='<div class="note">'+esc(g.semantic_difference_candidate)+'。以上保留原词典的全部适用义项，语境关系仍需审阅。</div>';
if(g.eeg){const d=g.eeg;h+='<div class="eeg"><strong>'+esc(d.case_id)+' · 两套实验的整句 EEG 窗口</strong><p>中文：'+esc(d.chinese_text)+'<br>日语作者 ASR：'+esc(d.japanese_asr_label)+'</p><div class="links"><a href="'+esc(d.plot)+'">查看对照图</a><a href="'+esc(d.chinese_csv)+'" download>中文波形 CSV</a><a href="'+esc(d.japanese_csv)+'" download>日语波形 CSV</a><a href="'+esc(d.chinese_manifest)+'">中文来源</a><a href="'+esc(d.japanese_manifest)+'">日语来源</a></div>';if($('filter').value==='eeg')h+='<img loading="lazy" src="'+esc(d.plot)+'" alt="'+esc(g.word)+'的两套整句EEG样例">';h+='</div>';}
return h+'<details><summary>查看完整词条、来源和核验字段</summary><pre>'+esc(JSON.stringify(g,null,2))+'</pre></details></article>';}
function show(){const q=$('query').value.trim().toLowerCase(),f=$('filter').value,size=+$('size').value;const found=DATA.filter(g=>(f==='all'||f==='eeg'&&g.eeg||f==='text'&&hasText(g)||f==='difference'&&g.semantic_difference_candidate)&&(!q||JSON.stringify(g).toLowerCase().includes(q)));const pages=Math.max(1,Math.ceil(found.length/size));page=Math.min(page,pages-1);$('cards').innerHTML=found.slice(page*size,(page+1)*size).map(card).join('');$('result-count').textContent='找到 '+found.length+' 个不同词';$('page').textContent=(page+1)+' / '+pages;$('prev').disabled=page===0;$('next').disabled=page===pages-1;}
['query','filter','size'].forEach(id=>$(id).addEventListener(id==='query'?'input':'change',()=>{page=0;show()}));$('prev').onclick=()=>{page--;show()};$('next').onclick=()=>{page++;show()};$('eeg-count').textContent=SUMMARY.dictionary_groups_with_eeg;$('text-count').textContent=SUMMARY.dictionary_groups_with_text_record;show();
</script></body></html>'''

if __name__=='__main__':main()
