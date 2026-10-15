#!/usr/bin/env python3
"""Build an entirely offline viewer for the explicitly synthetic EEG package."""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path


def validate_viewer(data: dict) -> None:
    names = data.get("channel_names", [])
    times = data.get("times_s", [])
    words = data.get("words", [])
    if len(names) != 64 or len(set(names)) != 64:
        raise ValueError("viewer-data must contain 64 distinct channel_names")
    if len(times) < 2 or any(not math.isfinite(t) for t in times):
        raise ValueError("times_s must contain at least two finite sample times")
    if any(b <= a for a, b in zip(times, times[1:])):
        raise ValueError("times_s must be strictly increasing")
    sfreq = data.get("sfreq_hz", 0)
    if not isinstance(sfreq, (int, float)) or not math.isfinite(sfreq) or sfreq <= 0:
        raise ValueError("sfreq_hz must be positive and finite")
    if any(not math.isclose(b - a, 1 / sfreq, rel_tol=0, abs_tol=1e-8)
           for a, b in zip(times, times[1:])):
        raise ValueError("times_s spacing must agree with sfreq_hz within 1e-8 seconds")
    if not words or len({str(w["id"]) for w in words}) != len(words):
        raise ValueError("words must have distinct IDs")
    for word in words:
        for language in ("zh", "ja"):
            rows = word.get(language, [])
            if len(rows) != 64 or any(len(row) != len(times) for row in rows):
                raise ValueError(f"{word['id']} {language}: expected 64 by {len(times)} samples")
            if any(isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v)
                   for row in rows for v in row):
                raise ValueError(f"{word['id']} {language}: samples must be finite numbers")


def script_json(value: object) -> str:
    # Prevent a data string from ending its inert JSON script element.
    return (json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
            .replace("<", "\\u003c").replace("\u2028", "\\u2028").replace("\u2029", "\\u2029"))


HTML = r'''<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>64 通道合成 EEG · 离线查看器</title>
<style>
:root{color-scheme:light;--ink:#163247;--muted:#607c91;--blue:#1769b0;--teal:#168178;--line:#d8e6ef;--pale:#f3f8fc}
*{box-sizing:border-box}body{margin:0;background:var(--pale);color:var(--ink);font:15px/1.6 system-ui,-apple-system,"Segoe UI",sans-serif}
button,input,select{font:inherit}button,select,input[type=search]{border:1px solid #b9cedd;border-radius:7px;padding:8px 11px;background:white;color:var(--ink)}button{cursor:pointer}button:hover{background:#e8f2fa}button.primary{background:var(--blue);color:white;border-color:var(--blue)}button:focus-visible,input:focus-visible,select:focus-visible,a:focus-visible{outline:3px solid #8bbfe5;outline-offset:2px}
.banner{position:sticky;top:0;z-index:5;background:#174974;color:white;padding:11px 20px;text-align:center;font-weight:650;box-shadow:0 2px 8px #143d5a15}.banner span{white-space:nowrap}.word-grid{display:grid;grid-template-columns:repeat(10,minmax(92px,1fr));gap:8px;margin-top:15px;overflow-x:auto;padding:1px 1px 6px}.word-button{text-align:left;line-height:1.4;padding:9px 11px;min-width:0}.word-button strong{display:block;font-size:21px}.word-button small{display:block;font-size:11px;color:var(--muted);margin-top:3px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}.word-button[aria-pressed=true]{background:#e7f2fc;border-color:var(--blue);box-shadow:inset 0 0 0 1px var(--blue)}
main{max-width:1400px;margin:auto;padding:25px 22px 40px}h1{font-size:27px;line-height:1.25;margin:0 0 9px}p{margin:7px 0}.muted{color:var(--muted)}.subtitle{max-width:900px}.card{background:white;border:1px solid var(--line);border-radius:11px;padding:19px;margin-top:18px}.controls{display:flex;align-items:center;gap:12px;flex-wrap:wrap}.controls label{display:flex;align-items:center;gap:8px}.grow{flex:1;min-width:235px}.grow select{width:100%}.word-title{font-size:30px;margin:12px 0 0}.tag{display:inline-block;font-size:12px;color:#286481;background:#e9f4fa;padding:3px 8px;border-radius:5px;margin-left:10px;vertical-align:middle}.note{font-size:13px;color:var(--muted)}.divider{height:1px;background:var(--line);margin:16px 0}.channel-tools{display:flex;gap:8px;align-items:center;flex-wrap:wrap}.channel-tools input{flex:1;min-width:210px}.count{font-variant-numeric:tabular-nums;color:var(--muted);font-size:13px}.channel-checks{display:grid;grid-template-columns:repeat(auto-fill,minmax(83px,1fr));gap:7px;padding:13px 0 2px}.channel-checks label{display:flex;align-items:center;gap:6px;padding:4px;border-radius:5px;background:var(--pale);font-size:13px}.channel-checks input{accent-color:var(--blue)}details{margin-top:12px}summary{cursor:pointer;color:var(--blue);font-size:14px}.playback{display:grid;grid-template-columns:auto minmax(180px,1fr) auto;gap:15px;align-items:center}.time-control{width:100%;accent-color:var(--blue)}output{font-variant-numeric:tabular-nums;white-space:nowrap}.play-options{display:flex;gap:15px;align-items:center;flex-wrap:wrap;margin-top:10px;font-size:13px}.play-options label{display:flex;gap:6px;align-items:center}.play-options select{padding:4px 7px}.readout{margin-left:auto;font-variant-numeric:tabular-nums}.plot-labels{display:grid;grid-template-columns:1fr 1fr;gap:16px;margin:18px 0 9px}.plot-label{border-radius:7px;padding:11px 14px;background:#edf8f7;border-left:4px solid #00888f}.plot-label.ja{background:#fff6e9;border-color:#c4770d}.plot-label strong{display:block;font-size:16px}.plot-label span{font-size:13px;color:var(--muted)}.trace-scroll{height:min(65vh,740px);min-height:300px;overflow:auto;border:1px solid var(--line);border-radius:7px;background:#fff}.plot-pair{display:grid;grid-template-columns:1fr 1fr;gap:16px;min-width:700px}.plot-panel{position:relative;min-width:0;overflow:hidden}canvas{display:block;width:100%;touch-action:pan-y}.cursor{pointer-events:none;position:absolute;top:30px;bottom:24px;border-left:1.5px solid #db6246;z-index:1}.cursor::before{content:"";position:absolute;top:0;left:-4px;border-top:6px solid #db6246;border-left:4px solid transparent;border-right:4px solid transparent}.empty{text-align:center;color:var(--muted);padding:45px 20px}.asset-links{display:flex;gap:10px;flex-wrap:wrap;margin-top:13px}a{color:var(--blue);text-decoration:none}a:hover{text-decoration:underline}.asset-links a{padding:7px 11px;border:1px solid var(--line);border-radius:6px;font-size:13px}.provenance{font-size:13px;color:var(--muted);margin-top:19px}#error{display:none;border:1px solid #d69a84;background:#fff3ec;padding:16px;border-radius:8px;white-space:pre-wrap}
@media(max-width:720px){main{padding:20px 12px 30px}.banner{font-size:12px;padding:10px}.card{padding:13px}.playback{gap:9px;grid-template-columns:auto minmax(90px,1fr) auto}.plot-labels{gap:8px}.plot-label{padding:9px;font-size:12px}.plot-label strong{font-size:14px}.readout{margin-left:0;width:100%}h1{font-size:23px}}
</style>
</head>
<body>
<div class="banner" role="note">合成模拟 / SYNTHETIC <span>— 非实测；差异为模型设定</span></div>
<main>
<h1>64 通道合成 EEG 查看器</h1>
<p class="subtitle muted">在同一时间轴和振幅比例下查看两组人工生成的信号。词形与读音用于影片场景，曲线不代表真实中文或日语脑电反应。</p>
<div id="error" role="alert"></div>
<section class="card" aria-label="词项选择">
 <div class="controls">
  <button id="previous" type="button" aria-label="上一个词">← 上一个</button>
  <label class="grow">词项 <select id="word-select" aria-label="选择词项"></select></label>
  <button id="next" type="button" aria-label="下一个词">下一个 →</button>
 </div>
 <div id="word-cards" class="word-grid" aria-label="全部词项快捷选择"></div>
 <div class="word-title"><strong id="hanzi"></strong><span class="tag">全部信号均为合成</span></div>
 <p id="meaning" class="muted"></p>
 <div class="asset-links" id="asset-links"></div>
</section>
<section class="card" aria-label="波形显示设置">
 <div class="controls">
  <label>共同量程 <select id="amplitude"><option value="10">±10 µV</option><option value="20" selected>±20 µV</option><option value="40">±40 µV</option><option value="80">±80 µV</option><option value="160">±160 µV</option></select></label>
  <span class="note">左右共用一个量程；超出通道格的波形会在格内裁切。</span>
 </div>
 <div class="divider"></div>
 <div class="channel-tools">
  <input id="channel-search" type="search" placeholder="筛选通道，如 Cz 或 C3,C4" aria-label="筛选通道名称">
  <button id="all-channels" type="button">全部 64 通道</button>
  <button id="central-channels" type="button">中央区域</button>
  <button id="clear-channels" type="button">清空</button>
  <span id="channel-count" class="count"></span>
 </div>
 <details><summary>逐个选择通道</summary><div id="channel-checks" class="channel-checks"></div></details>
</section>
<section class="card" aria-label="双侧 EEG 波形">
 <div class="playback">
  <button class="primary" id="play" type="button" aria-label="播放时间游标">▶ 播放</button>
  <input id="time" class="time-control" type="range" min="-1" max="4" value="-1" step="0.00390625" aria-label="时间游标，单位秒">
  <output id="time-label" for="time">−1.000 s</output>
 </div>
 <div class="play-options">
  <label>速度 <select id="speed"><option value="0.25">¼×</option><option value="0.5" selected>½×</option><option value="1">1×</option><option value="2">2×</option></select></label>
  <label><input id="loop" type="checkbox" checked>循环</label>
  <span class="note">点击波形可定位；滚动查看全部通道。0 秒为设定的模拟事件。</span>
  <span id="readout" class="readout muted"></span>
 </div>
 <div class="plot-labels">
  <div class="plot-label"><strong>中文内言语 · 模拟场景 A</strong><span id="zh-reading"></span></div>
  <div class="plot-label ja"><strong>日语训读内言语 · 模拟场景 B</strong><span id="ja-reading"></span></div>
 </div>
 <div id="trace-scroll" class="trace-scroll">
  <div id="plot-pair" class="plot-pair">
   <div class="plot-panel" id="zh-panel"><canvas id="zh-canvas" aria-label="中文场景的64通道合成波形"></canvas><div id="zh-cursor" class="cursor"></div></div>
   <div class="plot-panel" id="ja-panel"><canvas id="ja-canvas" aria-label="日语场景的64通道合成波形"></canvas><div id="ja-cursor" class="cursor"></div></div>
  </div>
  <div id="empty" class="empty" hidden>没有选中的通道。请调整筛选或选择“全部 64 通道”。</div>
 </div>
 <p class="note">记录区间为 [−1, 4) 秒，4 秒为右边界。每条通道中央细线为 0 µV；上下界由共同量程确定。此页面不进行语言差异、脑区功能或分类准确率推断。</p>
</section>
<p class="provenance">离线页面：所有交互信号已内嵌，打开后无需网络。图、视频与原始合成数据的链接位于同一解压目录中。<br>合成模拟 / SYNTHETIC — 非实测；差异为模型设定。</p>
</main>
<script id="manifest-data" type="application/json">__MANIFEST_JSON__</script>
<script id="viewer-data" type="application/json">__VIEWER_JSON__</script>
<script>
'use strict';
(() => {
try {
 const manifest=JSON.parse(document.getElementById('manifest-data').textContent);
 const data=JSON.parse(document.getElementById('viewer-data').textContent);
 const $=id=>document.getElementById(id);
 const names=data.channel_names, times=data.times_s, words=data.words;
 const metadata=new Map((manifest.words||[]).map(w=>[String(w.id),w]));
 const selected=new Set(names); let wordIndex=0, visible=[], cursorTime=times[0];
 let playing=false, requestId=0, lastFrame=0, hoverChannel=null;
 const axisMin=-1, axisMax=4, rowHeight=48, topMargin=35, bottomMargin=29, leftMargin=48, rightMargin=13;
 const unit=String(data.amplitude_unit||data.unit||data.units||'uV').toLowerCase().trim();
 const unitFactor=['v','volt','volts'].includes(unit)?1e6:1;
 const canvases=[$('zh-canvas'),$('ja-canvas')], cursorElements=[$('zh-cursor'),$('ja-cursor')];
 let layoutWidth=0;
 const word=()=>words[wordIndex];
 const sampleIndex=t=>Math.max(0,Math.min(times.length-1,Math.round((t-times[0])*data.sfreq_hz)));
 const valueAt=(lang,ch,idx)=>word()[lang][ch][idx]*unitFactor;
 const signed=v=>(v>=0?'+':'')+v.toFixed(2);

 words.forEach((w,i)=>{
  const o=document.createElement('option');o.value=String(i);o.textContent=`${w.id} · ${w.hanzi} · ${w.meaning_zh||''}`;$('word-select').append(o);
  const button=document.createElement('button'),title=document.createElement('strong'),reading=document.createElement('small');
  button.type='button';button.className='word-button';button.dataset.wordIndex=String(i);button.setAttribute('aria-pressed','false');
  title.textContent=w.hanzi;reading.textContent=`${w.pinyin||''} · ${w.kunyomi||''}`;button.append(title,reading);button.addEventListener('click',()=>showWord(i));$('word-cards').append(button);
 });
 names.forEach(name=>{
  const label=document.createElement('label'),input=document.createElement('input');
  input.type='checkbox';input.checked=true;input.dataset.channel=name;input.setAttribute('aria-label',`显示 ${name}`);
  input.addEventListener('change',()=>{input.checked?selected.add(name):selected.delete(name);drawAll();});
  label.append(input,document.createTextNode(name));$('channel-checks').append(label);
 });
 function setChannels(channels){selected.clear();channels.forEach(ch=>selected.add(ch));document.querySelectorAll('[data-channel]').forEach(input=>input.checked=selected.has(input.dataset.channel));$('channel-search').value='';drawAll();}
 function updateVisible(){
  const tokens=$('channel-search').value.trim().toLowerCase().split(/[\s,，]+/).filter(Boolean);
  visible=names.map((name,index)=>({name,index})).filter(ch=>selected.has(ch.name)&&(!tokens.length||tokens.some(q=>ch.name.toLowerCase().includes(q))));
  $('channel-count').textContent=`显示 ${visible.length} / 64 通道`;
 }
 function localPath(value){if(typeof value!=='string'||!value||/^[a-z][a-z0-9+.-]*:/i.test(value)||value.startsWith('/')||value.startsWith('\\')||value.split(/[\\/]/).includes('..'))return null;return value;}
 function addAsset(label,path,download){path=localPath(path);if(!path)return;const a=document.createElement('a');a.textContent=label;a.href=path;if(download)a.download='';else{a.target='_blank';a.rel='noopener';}$('asset-links').append(a);}
 function showWord(index){
  wordIndex=(index+words.length)%words.length;$('word-select').value=String(wordIndex);
  document.querySelectorAll('[data-word-index]').forEach(button=>button.setAttribute('aria-pressed',String(Number(button.dataset.wordIndex)===wordIndex)));
  const w=word(), m=metadata.get(String(w.id))||w;
  $('hanzi').textContent=w.hanzi||m.hanzi||'';
  $('meaning').textContent=w.meaning_zh||m.meaning_zh||'';
  $('zh-reading').textContent=`拼音：${w.pinyin||m.pinyin||'—'}`;
  $('ja-reading').textContent=`假名：${w.kunyomi||m.kunyomi||'—'}${m.romaji?' · '+m.romaji:''}`;
  $('asset-links').replaceChildren();
  addAsset('64 通道总图',m.figures&&m.figures.all64,false);addAsset('重点通道图',m.figures&&m.figures.focus,false);addAsset('词项预览视频',m.video,false);
  const files=m.data||{};addAsset('中文合成 CSV',files.zh_csv,true);addAsset('日语合成 CSV',files.ja_csv,true);addAsset('中文合成 EDF',files.zh_edf,true);addAsset('日语合成 EDF',files.ja_edf,true);
  hoverChannel=null;drawAll();
 }
 function drawPanel(canvas,lang,color){
  const width=Math.floor(canvas.parentElement.clientWidth),height=topMargin+Math.max(1,visible.length)*rowHeight+bottomMargin;
  if(width<70)return;
  const dpr=Math.min(window.devicePixelRatio||1,2);
  canvas.width=Math.round(width*dpr);canvas.height=Math.round(height*dpr);canvas.style.height=height+'px';
  const ctx=canvas.getContext('2d');ctx.scale(dpr,dpr);ctx.fillStyle='#ffffff';ctx.fillRect(0,0,width,height);
  const plotWidth=width-leftMargin-rightMargin, range=Number($('amplitude').value), yScale=(rowHeight*.41)/range;
  const xOf=t=>leftMargin+(t-axisMin)/(axisMax-axisMin)*plotWidth;
  ctx.font='11px system-ui,sans-serif';ctx.fillStyle='#647e90';ctx.textBaseline='middle';ctx.textAlign='center';
  for(let tick=-1;tick<=4;tick++){
   const x=xOf(tick);ctx.beginPath();ctx.strokeStyle=tick===0?'#9db6c8':'#e0ebf2';ctx.setLineDash(tick===0?[4,3]:[]);ctx.moveTo(x,topMargin-5);ctx.lineTo(x,height-bottomMargin+2);ctx.stroke();ctx.setLineDash([]);
   ctx.fillText((tick===0?'0 · 事件':tick+' s'),x,17);ctx.fillText(tick+' s',x,height-12);
  }
  ctx.textAlign='right';
  visible.forEach((ch,row)=>{
   const center=topMargin+(row+.5)*rowHeight;
   if(row%2===0){ctx.fillStyle='#f7fafc';ctx.fillRect(leftMargin,center-rowHeight/2+2,plotWidth,rowHeight-4);}
   ctx.beginPath();ctx.strokeStyle='#e7eef3';ctx.moveTo(leftMargin,center);ctx.lineTo(width-rightMargin,center);ctx.stroke();
   ctx.fillStyle='#49677d';ctx.fillText(ch.name,leftMargin-9,center);
   ctx.save();ctx.beginPath();ctx.rect(leftMargin,center-rowHeight/2+3,plotWidth,rowHeight-6);ctx.clip();
   ctx.beginPath();ctx.strokeStyle=color;ctx.lineWidth=.85;
   const vals=word()[lang][ch.index];
   for(let i=0;i<times.length;i++){
    const x=xOf(times[i]),y=center-vals[i]*unitFactor*yScale;
    i===0?ctx.moveTo(x,y):ctx.lineTo(x,y);
   }
   ctx.stroke();ctx.restore();
  });
  ctx.save();ctx.textAlign='right';ctx.textBaseline='top';ctx.fillStyle='#6b89a066';ctx.font='bold 12px system-ui,sans-serif';ctx.fillText('SYNTHETIC · 非实测',width-rightMargin-5,topMargin+5);ctx.restore();
 }
 function drawAll(){
  updateVisible();$('empty').hidden=visible.length>0;$('plot-pair').style.display=visible.length?'grid':'none';
  if(visible.length){drawPanel(canvases[0],'zh','#00888f');drawPanel(canvases[1],'ja','#c4770d');layoutWidth=$('trace-scroll').clientWidth;}
  updateCursor();
 }
 function updateCursor(){
  const idx=sampleIndex(cursorTime);cursorTime=times[idx];$('time').value=cursorTime;$('time-label').textContent=cursorTime.toFixed(3)+' s';
  canvases.forEach((canvas,i)=>{const width=canvas.parentElement.clientWidth;cursorElements[i].style.left=(leftMargin+(cursorTime-axisMin)/(axisMax-axisMin)*(width-leftMargin-rightMargin))+'px';});
  const focus=visible.find(ch=>ch.index===hoverChannel)||visible.find(ch=>ch.name.toLowerCase()==='cz')||visible[0];
  $('readout').textContent=focus?`${focus.name} · A ${signed(valueAt('zh',focus.index,idx))} / B ${signed(valueAt('ja',focus.index,idx))} µV`:'';
 }
 function setTime(t){cursorTime=Math.max(times[0],Math.min(times[times.length-1],t));updateCursor();}
 let playbackTime=times[0];
 function tick(now){
  if(!playing)return;
  if(lastFrame)playbackTime+=(now-lastFrame)/1000*Number($('speed').value);
  lastFrame=now;
  if(playbackTime>times[times.length-1]){
   if($('loop').checked)playbackTime=times[0];else{setTime(times[times.length-1]);pause();return;}
  }
  setTime(playbackTime);requestId=requestAnimationFrame(tick);
 }
 function pause(){playing=false;lastFrame=0;cancelAnimationFrame(requestId);$('play').textContent='▶ 播放';$('play').setAttribute('aria-label','播放时间游标');}
 function play(){playing=true;lastFrame=0;playbackTime=cursorTime>=times[times.length-1]?times[0]:cursorTime;$('play').textContent='Ⅱ 暂停';$('play').setAttribute('aria-label','暂停时间游标');requestId=requestAnimationFrame(tick);}
 $('play').addEventListener('click',()=>playing?pause():play());
 $('time').min=times[0];$('time').max=times[times.length-1];$('time').step=1/data.sfreq_hz;
 $('time').addEventListener('input',()=>{pause();setTime(Number($('time').value));});
 $('previous').addEventListener('click',()=>showWord(wordIndex-1));$('next').addEventListener('click',()=>showWord(wordIndex+1));
 $('word-select').addEventListener('change',()=>showWord(Number($('word-select').value)));
 $('amplitude').addEventListener('change',drawAll);$('channel-search').addEventListener('input',drawAll);
 $('all-channels').addEventListener('click',()=>setChannels(names));$('clear-channels').addEventListener('click',()=>setChannels([]));
 $('central-channels').addEventListener('click',()=>setChannels(names.filter(name=>/^(FC|C|CP)([1-6]|z)$/i.test(name))));
 canvases.forEach(canvas=>{
  function locate(event){
   const rect=canvas.getBoundingClientRect(), x=event.clientX-rect.left,y=event.clientY-rect.top;
   const row=Math.floor((y-topMargin)/rowHeight);hoverChannel=visible[row]?visible[row].index:null;
   pause();setTime(axisMin+(x-leftMargin)/(rect.width-leftMargin-rightMargin)*(axisMax-axisMin));
  }
  canvas.addEventListener('pointerdown',event=>{canvas.setPointerCapture(event.pointerId);locate(event);});
  canvas.addEventListener('pointermove',event=>{if(event.buttons)locate(event);});
 });
 if(window.ResizeObserver){new ResizeObserver(()=>{if(Math.abs($('trace-scroll').clientWidth-layoutWidth)>1)drawAll();}).observe($('trace-scroll'));}else{window.addEventListener('resize',drawAll);}
 document.addEventListener('visibilitychange',()=>{if(document.hidden)pause();});
 showWord(0);
} catch(error){const box=document.getElementById('error');box.style.display='block';box.textContent='页面数据无法载入：'+error.message;}
})();
</script>
</body>
</html>
'''


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--package", type=Path,
                        default=Path(__file__).resolve().parents[1] / "package")
    args = parser.parse_args()
    package = args.package.resolve()
    manifest = json.loads((package / "manifest.json").read_text(encoding="utf-8"))
    viewer = json.loads((package / "viewer-data.json").read_text(encoding="utf-8"))
    validate_viewer(viewer)
    html = HTML.replace("__MANIFEST_JSON__", script_json(manifest)).replace("__VIEWER_JSON__", script_json(viewer))
    output = package / "index.html"
    output.write_text(html, encoding="utf-8")
    print(json.dumps({"output": str(output), "bytes": output.stat().st_size,
                      "words": len(viewer["words"]), "channels": len(viewer["channel_names"]),
                      "offline_embedded": True, "synthetic_only": True}, ensure_ascii=False))


if __name__ == "__main__":
    main()
