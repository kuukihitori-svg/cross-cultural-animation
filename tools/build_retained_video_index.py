"""Build the offline, video-only Liz library without changing video or audit data.

The inventory is historical provenance. Active links are restricted to retained
videos in the main library and the explicitly retained 44-MOV delivery directory.
Run from any directory with Python 3. No third-party packages are required.
"""

from __future__ import annotations

import hashlib
import html
import json
import os
import re
import shutil
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote


ROOT = Path(__file__).resolve().parents[1]
LIBRARY = ROOT / "丽兹素材库"
MOV_ROOT = Path("D:/丽兹全部修正透明MOV_44段")
AUDIT = ROOT / "任务归档/清理核对"
INVENTORY = AUDIT / "透明视频完整盘点_子任务.json"
HISTORY = ROOT / "任务归档/索引历史源码"
V6 = LIBRARY / "单段修正/LZ034/20261008_resume_v6"
MARKER = "liz-retained-video-index-v1"


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def sha256(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for block in iter(lambda: stream.read(4 * 1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def write_json(path, data):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def allowed_path(path):
    try:
        relative = path.relative_to(LIBRARY)
        return not any(part == ".cache" or "暂存" in part for part in relative.parts)
    except ValueError:
        return path.parent == MOV_ROOT


def href(path):
    try:
        return quote(path.relative_to(LIBRARY).as_posix(), safe="/")
    except ValueError:
        return path.as_uri()


def version_label(path):
    if path.parent == MOV_ROOT:
        return "44段剪映 MOV 汇总 · 旧 v5" if "LZ034" in path.name else "剪映 MOV · 统一校色"
    text = path.relative_to(LIBRARY).as_posix()
    if "20261008_resume_v6" in text:
        return "最新 v6 · 剪映 MOV" if path.suffix.lower() == ".mov" else "最新 v6 · 透明 WebM"
    if text.startswith("统一校色/"):
        return "统一校色 · 旧 v5（用户确认）" if "LZ034" in path.name else "统一校色 · 透明 WebM"
    match = re.search(r"校色样片/(v\d+)/", text)
    if match:
        return f"历史校色样片 {match.group(1)} · 透明 WebM"
    return "原色抠像 · 透明 WebM"


def rank(path):
    value = str(path).replace("\\", "/")
    return (0 if "20261008_resume_v6" in value else 1 if "/统一校色/" in value else 2 if path.parent == MOV_ROOT else 3, value)


def clean_transition(edge):
    fields = ("id", "source", "target", "source_frame", "target_frame", "rating", "loop_rating", "reason", "appearance_compatible", "verified_by", "recommended", "notes", "verified")
    result = {key: edge[key] for key in fields if key in edge}
    alignment = edge.get("normalized_alignment")
    if alignment:
        result["normalized_alignment"] = {key: value for key, value in alignment.items() if key != "comparison_path"}
    return result


def archive_html(path):
    source = path.read_bytes()
    if MARKER.encode() in source:
        return None
    relative = path.relative_to(LIBRARY)
    destination = HISTORY / relative.parent / f"{relative.name}.{hashlib.sha256(source).hexdigest()[:12]}.txt"
    destination.parent.mkdir(parents=True, exist_ok=True)
    if not destination.exists():
        destination.write_bytes(source)
    assert sha256(destination) == hashlib.sha256(source).hexdigest()
    return str(destination)


HTML = r'''<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="generator" content="liz-retained-video-index-v1"><title>丽兹 · 透明视频素材库</title>
<style>
:root{color-scheme:light;--ink:#302b3c;--muted:#70687e;--purple:#65528e;--line:#ddd6e6;--paper:#fff;--wash:#f5f2f8;--soft:#eee7f7;--green:#315f51}*{box-sizing:border-box}body{margin:0;background:var(--wash);color:var(--ink);font:15px/1.6 "Segoe UI","Microsoft YaHei",sans-serif}button,input,select{font:inherit}button,a,select,input{outline-offset:3px}button{cursor:pointer}a{color:var(--purple);text-underline-offset:3px}header{padding:26px max(24px,calc((100vw - 1500px)/2));background:#302b3c;color:white}header p{margin:6px 0;color:#e1d9ed}h1{font-weight:600;font-size:28px;margin:0;letter-spacing:.03em}.eyebrow{font-size:12px;letter-spacing:.16em;color:#c5b5de}nav{display:flex;gap:22px;flex-wrap:wrap;margin-top:13px;font-size:13px}nav a{color:#eee3ff}.shell{max-width:1500px;margin:auto;padding:24px;display:grid;grid-template-columns:310px minmax(0,1fr);gap:24px}.side,.detail{min-width:0}.search-box{position:sticky;top:18px}input,select{border:1px solid var(--line);border-radius:7px;padding:8px 10px;background:white;color:var(--ink);max-width:100%}#search{width:100%;margin-bottom:10px}.filters{display:flex;gap:8px}.filters select{width:50%;font-size:13px}.count{font-size:12px;color:var(--muted);margin:10px 0}.list{display:grid;gap:7px;max-height:calc(100vh - 205px);overflow:auto;padding:2px}.clip{display:block;width:100%;padding:12px;text-align:left;border:1px solid var(--line);border-radius:8px;background:var(--paper);color:var(--ink)}.clip:hover{border-color:#8f79b4}.clip[aria-current=true]{border-color:var(--purple);background:var(--soft);box-shadow:inset 3px 0 var(--purple)}.clip b{color:var(--purple);font-size:12px;margin-right:9px}.clip small{display:block;color:var(--muted);font-size:11px;margin-top:3px}.panel{background:var(--paper);border:1px solid var(--line);border-radius:12px;overflow:hidden;margin-bottom:18px}.panel-body{padding:20px 24px}h2{margin:0;font-size:25px;font-weight:600}h3{font-size:17px;margin:0 0 12px}h4{font-size:14px;margin:15px 0 6px}.sub{color:var(--muted);font-size:13px}.tags{display:flex;gap:7px;flex-wrap:wrap;margin:10px 0}.tag{display:inline-block;background:var(--soft);color:var(--purple);border-radius:4px;padding:2px 8px;font-size:12px}.tag.green{background:#e9f3ee;color:var(--green)}.checker{background-color:#eee;background-image:linear-gradient(45deg,#d6d4d9 25%,transparent 25%),linear-gradient(-45deg,#d6d4d9 25%,transparent 25%),linear-gradient(45deg,transparent 75%,#d6d4d9 75%),linear-gradient(-45deg,transparent 75%,#d6d4d9 75%);background-size:28px 28px;background-position:0 0,0 14px,14px -14px,-14px 0}.screen{position:relative;display:grid;place-items:center;height:min(54vw,590px);min-height:260px}.screen video{display:block;width:100%;height:100%;max-height:590px;object-fit:contain}.screen.solid{background-image:none;background-color:#f1eafb}.screen.dark{background-image:none;background-color:#2b2833}.controls{padding:16px 24px;border-top:1px solid var(--line)}.row{display:flex;align-items:center;gap:10px;flex-wrap:wrap}.row select{flex:1;min-width:180px}.btn{padding:8px 13px;border:1px solid var(--line);border-radius:7px;background:var(--paper);color:var(--purple);text-decoration:none;display:inline-block;font-size:13px}.btn.primary{background:var(--purple);color:white;border-color:var(--purple)}.btn.small{padding:4px 9px;font-size:12px}.framebar{display:grid;grid-template-columns:auto minmax(60px,1fr) auto;gap:10px;align-items:center;margin-top:12px}.framebar input[type=range]{padding:0;width:100%;accent-color:var(--purple)}.framebar input[type=number]{width:84px}.time{font-variant-numeric:tabular-nums;font-size:12px;color:var(--muted);margin-top:6px}.segment{display:grid;grid-template-columns:155px minmax(0,1fr);gap:14px;padding:12px 0;border-top:1px solid #eee9f3}.segment:first-of-type{border-top:0}.segment p{margin:0}.segment .range{font-size:12px;color:var(--muted)}.segment .btn{margin-top:5px}.edge{padding:11px 0;border-top:1px solid #eee9f3}.edge p{margin:3px 0}.edge:first-of-type{border-top:0}.two{display:grid;grid-template-columns:1fr 1fr;gap:24px}.versions{width:100%;border-collapse:collapse;font-size:13px}.versions th,.versions td{padding:11px 8px;border-bottom:1px solid #eee9f3;text-align:left;vertical-align:top}.versions th{color:var(--muted);font-size:12px;font-weight:500}.versions code{font-size:11px;overflow-wrap:anywhere}.versions .sub{font-size:11px}summary{cursor:pointer;color:var(--purple)}details>p{margin:8px 0}.note{padding:12px 14px;background:#f6f2fa;border-left:3px solid #bcaad4;font-size:13px;margin:12px 0}.empty{padding:30px;color:var(--muted)}footer{max-width:1452px;margin:0 auto 30px;color:var(--muted);font-size:12px;padding:0 24px}#error{display:none;color:#8a342f;margin-top:10px}.history-list{max-height:180px;overflow:auto;font-size:11px;overflow-wrap:anywhere}.history-list p{margin:3px 0}li{margin:3px 0}@media(max-width:950px){.shell{grid-template-columns:240px minmax(0,1fr);gap:16px;padding:16px}.panel-body,.controls{padding:16px}.two{grid-template-columns:1fr;gap:12px}.segment{grid-template-columns:120px 1fr}}@media(max-width:700px){header{padding:22px 18px}.shell{display:block}.search-box{position:static}.list{display:flex;overflow:auto;max-height:none;margin-bottom:16px}.clip{min-width:190px}.screen{height:62vw;min-height:230px}.versions{font-size:12px}.versions th:nth-child(3),.versions td:nth-child(3){display:none}.segment{grid-template-columns:105px 1fr}h2{font-size:22px}}
</style></head><body>
<header><div class="eyebrow">LIZ / TRANSPARENT VIDEO LIBRARY</div><h1>丽兹 · 透明视频素材库</h1><p>44 段动作 · 143 份不同视频内容 · 保留原帧时间、兼用区间与衔接资料</p><nav><a href="索引/透明视频索引.json">视频结构化索引</a><a href="透明视频使用说明.txt">使用说明</a><a href="索引/assets.json">原始动作资料</a><a href="索引/transitions.json">原始衔接记录</a></nav></header>
<div class="shell"><aside class="side"><div class="search-box"><input id="search" type="search" placeholder="搜索编号、动作、用途…" aria-label="搜索素材"><div class="filters"><select id="reuse" aria-label="兼用评级"><option value="">全部兼用评级</option><option>推荐</option><option>有限</option></select><select id="loop" aria-label="循环评级"><option value="">全部循环评级</option><option>可直接循环</option><option>需过渡</option><option>不适合</option></select></div><div class="count" id="count"></div><div class="list" id="list"></div></div></aside><main class="detail" id="detail"></main></div>
<footer>透明视频内容按 SHA256 去重展示，同内容的保留路径仍可查看。原动作与端点评级沿用既有记录；此页整理未新增视觉验收。D 盘 MOV 使用本机文件链接，目录移动后需重建索引。所有播放与素材链接均指向保留的视频或索引文件。</footer>
<script id="video-data" type="application/json">__DATA__</script>
<script>
"use strict";
const data=JSON.parse(document.getElementById('video-data').textContent), byId=new Map(data.clips.map(a=>[a.id,a])), content=new Map(data.contents.map(v=>[v.sha256,v]));
const $=id=>document.getElementById(id), esc=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c])), fmt=v=>Number(v).toFixed(3), mb=n=>(n/1048576).toFixed(2)+' MB';
let selected=null, currentVideo=null, queuedFrame=null;
function link(v,label,klass='btn'){return `<a class="${klass}" href="${esc(v.href)}" target="_blank" rel="noopener">${esc(label)}</a>`}
function filter(){const q=$('search').value.trim().toLowerCase(),r=$('reuse').value,l=$('loop').value;const shown=data.clips.filter(a=>(!q||[a.id,a.short_name,a.summary,...a.reusable_tags,...a.action_segments.map(s=>s.description)].join(' ').toLowerCase().includes(q))&&(!r||a.reusable_rating===r)&&(!l||a.loop_rating===l));$('count').textContent=`${shown.length} / 44 段动作`;$('list').innerHTML=shown.map(a=>`<button class="clip" data-select="${a.id}" aria-current="${a.id===selected?.id}"><b>${a.id}</b>${esc(a.short_name)}<small>${a.frame_count} 帧 · ${fmt(a.duration_sec)} s · ${a.content_sha256.length} 份视频内容</small></button>`).join('')||'<p class="empty">没有匹配的动作</p>'}
function alignment(x){const a=x.normalized_alignment;if(!a)return '';const d=a.target_translation_delta_px||[];return `<p class="sub">后片整段平移 dx ${esc(d[0])} / dy ${esc(d[1])} px；脚位对齐不代表姿势或速度连续。${a.target_motion_union_outside_canvas_after_translation?'平移后部分动作超出当前画布，合成时需要扩大画布。':''}</p>`}
function edges(list,dir){if(!list.length)return '<p class="sub">暂无已记录候选。</p>';return list.map(x=>{const other=dir==='out'?x.target:x.source;return `<div class="edge"><button class="btn small" data-edge-id="${other}" data-edge-frame="${dir==='out'?x.target_frame:x.source_frame}">${dir==='out'?'→':'←'} ${other} ${esc(byId.get(other)?.short_name)}</button> <span class="tag">${esc(x.rating)}</span><p class="sub">原帧 #${x.source_frame} → #${x.target_frame}</p><p>${esc(x.reason)}</p>${alignment(x)}${x.notes?.length?`<p class="sub">${esc(x.notes.join('；'))}</p>`:''}</div>`}).join('')}
function select(id,frame=1){const a=byId.get(id);if(!a)return;selected=a;queuedFrame=frame;const videos=a.content_sha256.map(h=>content.get(h)),webms=videos.filter(v=>v.extension==='.webm'),preferred=content.get(a.preferred_webm_sha256),mov=content.get(a.preferred_mov_sha256),loop=a.loop_review;currentVideo=preferred;location.hash=id;
$('detail').innerHTML=`<section class="panel"><div class="panel-body"><div class="sub">${a.id} · ${a.frame_count} 帧 · ${fmt(a.duration_sec)} 秒 · ${data.canvas.join(' × ')}</div><h2>${esc(a.short_name)}</h2><div class="tags"><span class="tag green">兼用：${esc(a.reusable_rating)}</span><span class="tag">循环：${esc(a.loop_rating)}</span>${a.reusable_tags.map(t=>`<span class="tag">${esc(t)}</span>`).join('')}</div><p>${esc(a.summary)}</p>${a.id==='LZ034'?'<div class="note">当前首选为 2026-10-08 单段修正 v6。下方保留旧 v5 与原色版本；44 段 MOV 汇总里的 LZ034 属于旧版。</div>':''}</div><div class="screen checker" id="screen"><video id="player" controls playsinline preload="metadata" src="${esc(preferred.href)}"></video></div><div class="controls"><div class="row"><select id="videoVersion" aria-label="选择透明 WebM 版本">${webms.map(v=>`<option value="${v.sha256}" ${v.sha256===preferred.sha256?'selected':''}>${esc(v.label)}</option>`).join('')}</select>${link(mov,'剪映用 MOV','btn primary')}<button class="btn" id="background">切换底色</button></div><div class="framebar"><button class="btn small" id="prev">←</button><input id="frameRange" aria-label="原帧定位" type="range" min="1" max="${a.frame_count}" value="${frame}"><button class="btn small" id="next">→</button></div><div class="row"><label class="sub">原帧 <input id="frameNumber" aria-label="原帧号" type="number" min="1" max="${a.frame_count}" value="${frame}"></label><span class="time" id="frameTime"></span></div><div class="time">按索引中的原帧 PTS 定位视频；WebM 时间精度为毫秒。浏览器播放用于调用预览。</div><div class="sub" id="error">浏览器未能播放此 WebM。可使用下方文件链接在本机播放器打开。</div></div></section>
<section class="panel"><div class="panel-body"><h3>动作与兼用区间</h3>${a.action_segments.map(s=>`<div class="segment"><div><div class="range">#${s.start_frame}–#${s.end_frame}<br>${fmt(s.start_time_sec)}–${fmt(s.end_time_sec)} s</div><button class="btn small" data-frame="${s.start_frame}">定位起帧</button> <button class="btn small" data-frame="${s.end_frame}">末帧</button></div><p>${s.reuse_suitable?'<span class="tag green">可兼用</span> ':''}${esc(s.description)}</p></div>`).join('')}<p class="sub">区间包含首末帧；右端时间为末帧 PTS，末帧持续时长仍应计入裁切。</p></div></section>
<section class="panel"><div class="panel-body"><h3>首尾与衔接</h3><p><b>起姿：</b>${esc(a.start_pose)}<br><b>止姿：</b>${esc(a.end_pose)}</p><p class="sub">朝向：${esc(a.facing_start)} → ${esc(a.facing_end)}</p><div class="note">${esc(data.transition_note)}</div><h4>自身循环 · ${esc(a.loop_rating)}</h4><p>${esc(loop?.reason||a.loop_reason)}</p>${loop?alignment(loop):''}<div class="two"><div><h4>可接后续</h4>${edges(a.transitions_outgoing,'out')}</div><div><h4>可接前序</h4>${edges(a.transitions_incoming,'in')}</div></div><details><summary>推荐动作链与评级说明</summary>${data.priority_chains.map(c=>`<p>${c.ids.map(id=>`<button class="btn small" data-select="${id}">${id}</button>`).join(' → ')}<br><span class="sub">${esc(c.rating)}：${esc(c.reason)}</span></p>`).join('')}${Object.entries(data.rating_definitions).map(([k,v])=>`<p class="sub"><b>${esc(k)}</b>：${esc(v)}</p>`).join('')}</details></div></section>
<section class="panel"><div class="panel-body"><h3>全部透明版本 · ${videos.length} 份不同内容</h3><p class="sub">相同 SHA256 的文件归为同一内容；版本名称和保留路径均列在下面。</p><table class="versions"><thead><tr><th>版本与文件</th><th>格式 / 大小</th><th>SHA256</th></tr></thead><tbody>${videos.map(v=>`<tr><td><div>${esc(v.label)}${v.sha256===a.preferred_webm_sha256||v.sha256===a.preferred_mov_sha256?' <span class="tag green">首选</span>':''}</div>${link(v,'打开文件','btn small')}${v.extension==='.webm'?` <button class="btn small" data-version="${v.sha256}">此页播放</button>`:''}<div class="sub">${esc(v.display_path)}</div>${v.retained_locations.length>1?`<details><summary>${v.retained_locations.length} 个保留路径</summary>${v.retained_locations.map(p=>`<p>${link(p,p.label,'')}<br><span class="sub">${esc(p.display_path)}</span></p>`).join('')}</details>`:''}</td><td>${esc(v.extension.slice(1).toUpperCase())}<br>${mb(v.bytes)}</td><td><code>${v.sha256}</code></td></tr>`).join('')}</tbody></table></div></section>
<section class="panel"><div class="panel-body"><h3>调用备注</h3><ul>${a.quality_notes.map(x=>`<li>${esc(x)}</li>`).join('')}</ul><p class="sub">以上为原始动作与既有分离记录中的质量备注，原片水印、背景、发色与裙色描述不等同于最新校色版本外观。</p><details><summary>原片映射、尺度与归档说明</summary><p class="sub">原文件：${esc(a.source_filename)}<br>源 SHA256：${esc(a.source_sha256)}<br>原片外观分组：${esc(a.source_appearance_group)}<br>固定缩放：${esc(a.transform.scale)}；基准人物高 ${esc(a.transform.target_character_height)} px。</p><p class="sub">同一片段使用固定变换，保留弯腰、跳跃和自然大小变化。历史索引与验收记录保留原文；其中工程图片路径只作历史记录，不属于此入口的调用资源。</p></details></div></section>`;
const video=$('player');video.addEventListener('loadedmetadata',()=>{if(queuedFrame!==null){const f=queuedFrame;queuedFrame=null;seekFrame(f)}});video.addEventListener('timeupdate',updateTime);video.addEventListener('error',()=>{$('error').style.display='block'});$('videoVersion').addEventListener('change',e=>switchVersion(e.target.value));$('frameRange').addEventListener('input',e=>seekFrame(e.target.value));$('frameNumber').addEventListener('change',e=>seekFrame(e.target.value));$('prev').addEventListener('click',()=>seekFrame(Number($('frameNumber').value)-1));$('next').addEventListener('click',()=>seekFrame(Number($('frameNumber').value)+1));let bg=0;$('background').addEventListener('click',()=>{$('screen').className=['screen checker','screen solid','screen dark'][++bg%3]});filter();updateTime();}
function seekFrame(number){const f=Math.max(1,Math.min(selected.frame_count,Math.trunc(Number(number)||1))),video=$('player');video.pause();if(video.readyState<1){queuedFrame=f;return}video.currentTime=selected.frames[f-1].time_sec+0.001;$('frameRange').value=f;$('frameNumber').value=f;$('frameTime').textContent=`#${String(f).padStart(6,'0')} / ${selected.frame_count} · 原 PTS ${fmt(selected.frames[f-1].time_sec)} s`;}
function updateTime(){if(!selected)return;const video=$('player');let low=0,high=selected.frames.length-1;while(low<high){const middle=Math.ceil((low+high)/2);if(selected.frames[middle].time_sec<=video.currentTime+0.0005)low=middle;else high=middle-1}const f=low+1;$('frameRange').value=f;$('frameNumber').value=f;$('frameTime').textContent=`#${String(f).padStart(6,'0')} / ${selected.frame_count} · 原 PTS ${fmt(selected.frames[low].time_sec)} s · 播放 ${fmt(video.currentTime)} s`;}
function switchVersion(hash){const v=content.get(hash);if(!v||v.clip_id!==selected.id||v.extension!=='.webm')return;const video=$('player');queuedFrame=Number($('frameNumber').value);currentVideo=v;video.pause();video.src=v.href;$('videoVersion').value=hash;$('error').style.display='none';video.load();}
document.addEventListener('click',event=>{const b=event.target.closest('button');if(!b)return;if(b.dataset.select)select(b.dataset.select);if(b.dataset.edgeId)select(b.dataset.edgeId,Number(b.dataset.edgeFrame));if(b.dataset.frame)seekFrame(b.dataset.frame);if(b.dataset.version)switchVersion(b.dataset.version)});
for(const name of ['search','reuse','loop'])$(name).addEventListener(name==='search'?'input':'change',filter);
window.addEventListener('hashchange',()=>{const id=location.hash.slice(1);if(byId.has(id)&&id!==selected?.id)select(id)});
select(byId.has(location.hash.slice(1))?location.hash.slice(1):'LZ001');
</script></body></html>
'''


def main():
    started = datetime.now(timezone.utc).isoformat()
    protected = [LIBRARY / "索引/assets.json", LIBRARY / "索引/transitions.json", LIBRARY / "统一校色/v1/校色索引.json", V6 / "交付状态.json", V6 / "剪映交付状态.json"]
    protected_sha = {str(path): sha256(path) for path in protected}
    inventory = read_json(INVENTORY)
    assets = read_json(protected[0])
    transitions = read_json(protected[1])
    delivery = read_json(V6 / "交付状态.json")
    mov_delivery = read_json(V6 / "剪映交付状态.json")
    final_metadata = V6 / "metadata.json"
    if not final_metadata.exists():
        source_metadata = Path(delivery["candidate_metadata_path"])
        if sha256(source_metadata) != delivery["candidate_metadata_sha256"]:
            raise RuntimeError("LZ034 v6 metadata does not match delivery SHA")
        shutil.copyfile(source_metadata, final_metadata)
    if sha256(final_metadata) != delivery["candidate_metadata_sha256"]:
        raise RuntimeError("Retained LZ034 v6 metadata SHA mismatch")

    contents, checks = [], []
    for group in inventory["unique_contents"]:
        candidates = sorted({Path(path) for path in group["paths"] if allowed_path(Path(path))}, key=rank)
        if not candidates:
            raise RuntimeError(f"No retained representative for {group['sha256']}")
        locations = []
        ids = set()
        for path in candidates:
            if not path.is_file():
                raise FileNotFoundError(path)
            actual_sha = sha256(path)
            if actual_sha != group["sha256"] or path.stat().st_size != int(group["bytes"]):
                raise RuntimeError(f"Retained video bytes or SHA mismatch: {path}")
            match = re.search(r"LZ\d{3}", path.name)
            if not match:
                raise RuntimeError(f"Missing clip ID: {path}")
            ids.add(match.group())
            display = path.relative_to(LIBRARY).as_posix() if path.is_relative_to(LIBRARY) else str(path)
            locations.append({"path": str(path), "href": href(path), "display_path": display, "label": version_label(path)})
            checks.append({"path": str(path), "href": href(path), "bytes": path.stat().st_size, "sha256": actual_sha, "exists": True})
        if len(ids) != 1:
            raise RuntimeError(f"Same-content group has multiple clip IDs: {ids}")
        canonical = locations[0]
        contents.append({"clip_id": ids.pop(), "sha256": group["sha256"], "bytes": int(group["bytes"]), "extension": candidates[0].suffix.lower(), **canonical, "retained_locations": locations, "historical_inventory_copy_count": group["copy_count"], "historical_inventory_paths": group["paths"]})
    if len(contents) != 143 or len({c["sha256"] for c in contents}) != 143:
        raise RuntimeError("Expected exactly 143 unique video contents")

    clips = []
    for asset in assets["assets"]:
        clip_id = asset["id"]
        available = [c for c in contents if c["clip_id"] == clip_id]
        def find_file(path):
            return next(c for c in available if any(Path(p["path"]) == path for p in c["retained_locations"]))
        if clip_id == "LZ034":
            webm = next(c for c in available if c["sha256"] == delivery["video"]["sha256"])
            mov = next(c for c in available if c["sha256"] == mov_delivery["video_sha256"])
        else:
            webm = find_file(LIBRARY / f"统一校色/v1/视频/{clip_id}_校色.webm")
            mov = next(c for c in available if any(Path(p["path"]).parent == MOV_ROOT for p in c["retained_locations"]))
        preferred_order = {webm["sha256"]: 0, mov["sha256"]: 1}
        available.sort(key=lambda c: (preferred_order.get(c["sha256"], 2), c["label"], c["sha256"]))
        fields = ("id", "short_name", "summary", "start_pose", "end_pose", "facing_start", "facing_end", "reusable_tags", "reusable_rating", "loop_rating", "loop_reason", "frame_count", "duration_sec", "source_filename", "transform", "action_segments", "quality_notes")
        clip = {key: asset.get(key) for key in fields}
        clip.update({"source_sha256": asset["sha256"], "source_appearance_group": asset.get("appearance_group"), "frames": [{key: f[key] for key in ("frame", "time_sec", "duration_sec") if key in f} for f in asset["frames"]], "preferred_webm_sha256": webm["sha256"], "preferred_mov_sha256": mov["sha256"], "content_sha256": [c["sha256"] for c in available], "loop_review": clean_transition(asset["loop_review"]) if asset.get("loop_review") else None, "transitions_outgoing": [clean_transition(e) for e in asset.get("transitions_outgoing", [])], "transitions_incoming": [clean_transition(e) for e in asset.get("transitions_incoming", [])]})
        # Display the current white-skirt name while keeping original descriptions.
        if clip_id == "LZ014":
            clip["short_name"] = "白裙托掌"
            clip["source_short_name"] = asset["short_name"]
        if len(clip["frames"]) != asset["frame_count"]:
            raise RuntimeError(f"PTS coverage mismatch for {clip_id}")
        clips.append(clip)
    if len(clips) != 44 or sum(c["frame_count"] for c in clips) != 5204:
        raise RuntimeError("Expected 44 clips and 5204 original frame timestamps")

    data = {"schema_version": 1, "kind": "retained_transparent_video_library", "generated_at": started, "clip_count": 44, "frame_count": 5204, "unique_video_content_count": 143, "retained_video_file_count": len(checks), "canvas": assets["common_canvas_size"], "character_reference_height_px": assets["character_reference_height_px"], "historical_inventory": str(INVENTORY), "inventory_sha256": sha256(INVENTORY), "resource_policy": "Only href and retained_locations are active video resources. historical_inventory_paths are immutable historical provenance and may have been removed during approved cleanup.", "transition_note": "衔接评级继承原片端点与既有透明对齐记录，只覆盖已记录的 55 组候选。调用最新校色版本时仍需核对朝向、手势、外观和速度；平移量作用于目标整段。此次索引整理不代表重新验收拼接效果。", "rating_definitions": transitions["rating_definitions"], "priority_chains": transitions["priority_chains"], "transitions": [clean_transition(e) for e in transitions["transitions"]], "loops": [clean_transition(e) for e in transitions["loops"]], "lz034_latest": {"webm_sha256": delivery["video"]["sha256"], "mov_sha256": mov_delivery["video_sha256"], "metadata": final_metadata.relative_to(LIBRARY).as_posix(), "metadata_sha256": delivery["candidate_metadata_sha256"], "note": "The 44-MOV aggregate LZ034 and unified-colour LZ034 remain historical v5. Standalone 20261008_resume_v6 has explicit priority."}, "clips": clips, "contents": contents}

    archived, redirects = [], []
    old_pages = [path for path in LIBRARY.rglob("*.html") if allowed_path(path)]
    for page in old_pages:
        copied = archive_html(page)
        if copied:
            archived.append(copied)
        if page == LIBRARY / "index.html":
            continue
        relative = os.path.relpath(LIBRARY / "index.html", page.parent).replace("\\", "/")
        target = quote(relative, safe="/.")
        page.write_text(f'<!doctype html>\n<html lang="zh-CN"><head><meta charset="utf-8"><meta name="generator" content="{MARKER}"><meta http-equiv="refresh" content="0;url={html.escape(target)}"><title>丽兹透明视频素材库</title></head><body><p>入口已更新为透明视频索引。</p><p><a href="{html.escape(target)}">打开丽兹透明视频素材库</a></p></body></html>\n', encoding="utf-8")
        redirects.append({"path": str(page), "target": str(LIBRARY / "index.html"), "href": target})

    index_path = LIBRARY / "索引/透明视频索引.json"
    write_json(index_path, data)
    embedded = json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c").replace("&", "\\u0026")
    (LIBRARY / "index.html").write_text(HTML.replace("__DATA__", embedded), encoding="utf-8")
    instructions = """丽兹透明视频素材库 · 清理后的调用说明

双击本目录 index.html。页面内嵌数据，可离线检索44段动作、143份不同透明视频内容，以及5204个原帧时间戳。
默认播放统一校色 WebM；LZ034默认播放20261008_resume_v6。点击“剪映用MOV”打开对应ProRes 4444文件。
LZ034的44段MOV汇总和统一校色目录保留旧v5；最新v6 MOV与WebM位于 单段修正/LZ034/20261008_resume_v6。新入口已明确优先最新v6。
所有历史透明版本按稳定ID归类；SHA相同内容合并展示，保留路径仍可展开查看。原始盘点的重复交接路径仅作为历史来源记录，不能视为现存文件。

原帧号从1开始。滑块、原帧号输入框及动作区间按钮按time_sec定位视频，不按平均fps推算。浏览器使用WebM毫秒时间轴预览。
动作区间首尾帧均包含；右端时间为末帧PTS，剪辑时应包含该末帧的duration_sec。
兼用评级、动作文字、循环与55条衔接来自既有索引。这次整理未新增视觉验收，不改变原JSON验收状态。
原片水印、背景、发色、裙色等说明是历史动作资料；不表示最新校色视频仍有相同外观。
衔接请核对具体源帧/目标帧、朝向、手势和速度。normalized_alignment的平移量作用于后片整段，不保证姿势/速度无缝；请留意平移后的动作越界。
共同画布1792×1216，直立基准人物高840像素；每段固定缩放与平移，保留原动作大小变化。原片已有的画外裁切不补画。

PNG序列、蒙版、审图和缓存已从这个调用入口移除。保留的历史JSON内工程路径作为历史证据使用；新入口不依赖这些文件。
旧HTML源码字节原样保存在项目 任务归档/索引历史源码，扩展名为.txt；主素材库中保留的旧入口跳转到新的总入口。
原始动作资料：索引/assets.json；原始衔接记录：索引/transitions.json；视频调用数据：索引/透明视频索引.json。
本机D盘44段MOV使用file链接；整体移动项目或D盘目录后，请在脚本中更新MOV_ROOT，再运行 python tools/build_retained_video_index.py。
构建脚本仅读取与校验视频，不转码、不删除、不改写原JSON索引与验收状态；资源检查见 任务归档/清理核对/透明视频索引资源闭合检查.json。
"""
    (LIBRARY / "透明视频使用说明.txt").write_text(instructions, encoding="utf-8")

    internal_resources = [index_path, LIBRARY / "透明视频使用说明.txt", LIBRARY / "索引/assets.json", LIBRARY / "索引/transitions.json", final_metadata]
    assert all(path.is_file() for path in internal_resources)
    after = {str(path): sha256(path) for path in protected}
    if after != protected_sha:
        raise RuntimeError("Historical index or delivery state changed during build")
    report = {"created_at": datetime.now(timezone.utc).isoformat(), "status": "passed_filesystem_and_hash_resource_closure", "scope": "All active video hrefs, retained aliases, index/document resources and old-page redirect targets. This is not a new visual/video decode acceptance.", "unique_video_contents": len(contents), "retained_video_files": len(checks), "clips": len(clips), "original_frame_timestamps": sum(len(a["frames"]) for a in clips), "cross_clip_transitions": len(data["transitions"]), "loop_records": len(data["loops"]), "missing_resources": [], "sha_mismatches": [], "active_image_or_cache_links": [], "v6_metadata_copy_sha256": sha256(final_metadata), "original_json_unchanged": protected_sha == after, "original_json_sha256": after, "video_resources": checks, "index_and_document_resources": [str(p) for p in internal_resources], "redirects": redirects, "newly_archived_html_sources": archived, "new_index_sha256": sha256(index_path), "new_html_sha256": sha256(LIBRARY / "index.html")}
    write_json(AUDIT / "透明视频索引资源闭合检查.json", report)
    print(json.dumps({k: report[k] for k in ("status", "unique_video_contents", "retained_video_files", "clips", "original_frame_timestamps", "cross_clip_transitions", "original_json_unchanged")}, ensure_ascii=False))


if __name__ == "__main__":
    main()
