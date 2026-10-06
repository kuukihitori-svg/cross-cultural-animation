#!/usr/bin/env python3
"""Build the offline colour-sample review page and complete before/after sheets.

This tool reads preserved library RGBA and new sample RGBA. It never writes those
images, source videos, the main library index, or the colour-engine metadata.
Contact-sheet scaling is review-only and uses the same union crop on both images.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
from datetime import datetime, timezone
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageFont, ImageOps


EXPECTED_IDS = ("LZ001", "LZ009", "LZ014")
PAIRS_PER_PAGE = 12


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def digest(path):
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def local_path(root, value, kind="file"):
    p = Path(value)
    if p.is_absolute() or any(part == ".." for part in p.parts):
        raise ValueError(f"Sample path must stay under the sample directory: {value}")
    resolved = (root / p).resolve()
    if not resolved.is_relative_to(root.resolve()):
        raise ValueError(f"Sample path is outside its directory: {value}")
    if kind == "file" and not resolved.is_file():
        raise ValueError(f"Missing sample file: {value}")
    if kind == "dir" and not resolved.is_dir():
        raise ValueError(f"Missing sample directory: {value}")
    return resolved


def load_boundary_review(library, sample, cid, index_sha, revision=4, digest_fn=digest):
    """Load optional high-resolution review, rejecting stale or unbound proofs."""
    root = sample / "审阅" / "边界全帧"
    if not root.is_dir():
        return None
    candidates = {}
    for path in sorted(root.glob("manifest_*.json")):
        data = read_json(path)
        if data.get("clip_id") == cid:
            candidates[digest_fn(path)] = (path, data, [])
            continue
        for item in data.get("clips", []):
            if item.get("id") != cid or not item.get("manifest"):
                continue
            if data.get("sample_index_sha256") != index_sha:
                raise ValueError(f"{cid}: high-resolution boundary run index is stale: {path}")
            clip_path = local_path(root, item["manifest"])
            clip_sha = digest_fn(clip_path)
            if clip_sha != item.get("manifest_sha256"):
                raise ValueError(f"{cid}: high-resolution boundary clip manifest changed")
            candidates[clip_sha] = (clip_path, read_json(clip_path),
                                    [{"path": path.relative_to(sample).as_posix(), "sha256": digest_fn(path)}])
    if not candidates:
        return None
    if len(candidates) != 1:
        raise ValueError(f"{cid}: conflicting high-resolution boundary manifests")
    manifest_sha, (path, data, run_bindings) = next(iter(candidates.items()))
    if (data.get("clip_id") != cid or data.get("sample_revision") != revision or
            data.get("sample_index_sha256") != index_sha or data.get("frame_count") != 121 or
            data.get("pair_order") != f"left v1, right v{revision}"):
        raise ValueError(f"{cid}: high-resolution boundary manifest is stale or incomplete")
    source = library / "校色样片" / "v1" / "人物透明序列" / cid
    current = sample / "人物透明序列" / cid
    if (data.get("source_v1_metadata_sha256") != digest_fn(source / "metadata.json") or
            data.get("sample_metadata_sha256") != digest_fn(current / "metadata.json")):
        raise ValueError(f"{cid}: high-resolution boundary metadata binding is stale")
    frames = data.get("frames", [])
    if [r.get("frame") for r in frames] != list(range(1, 122)):
        raise ValueError(f"{cid}: high-resolution boundary proof must bind frames 1–121")
    for frame in frames:
        name = f"frame_{frame['frame']:06d}.png"
        for field, image in (("v1_rgb_sha256", source / name), ("sample_rgb_sha256", current / name),
                             ("skirt_mask_sha256", sample / "裙子蒙版" / cid / name),
                             ("jacket_mask_sha256", sample / "上衣保护蒙版" / cid / name)):
            if frame.get(field) != digest_fn(image):
                raise ValueError(f"{cid} #{frame['frame']}: high-resolution boundary {field} is stale")
    regions = {}
    for region in ("upper", "lower"):
        record = data.get("regions", {}).get(region, {})
        pages = record.get("pages", [])
        if [p.get("page") for p in pages] != list(range(1, 12)):
            raise ValueError(f"{cid}: missing {region} high-resolution boundary pages")
        copied, coverage = [], []
        for page in pages:
            image = local_path(root, page["path"])
            if digest_fn(image) != page.get("sha256"):
                raise ValueError(f"{cid}: high-resolution boundary page changed: {page['path']}")
            start, end = int(page["start_frame"]), int(page["end_frame"])
            coverage.extend(range(start, end+1))
            if page.get("frame_count") != end-start+1:
                raise ValueError(f"{cid}: {region} boundary page frame count differs")
            copied.append(dict(page, path=image.relative_to(sample).as_posix()))
        if coverage != list(range(1, 122)):
            raise ValueError(f"{cid}: {region} boundary pages must cover all 121 frames exactly once")
        regions[region] = {"bbox": record.get("bbox"), "pages": copied}
    layout = data.get("layout", {})
    if layout.get("columns") != 2 or layout.get("rows") != 6 or layout.get("per_version_viewport_width_px", 0) < 360:
        raise ValueError(f"{cid}: expected large two-column/six-row boundary review")
    return {"manifest_path": path.relative_to(sample).as_posix(), "manifest_sha256": manifest_sha,
            "run_manifest_bindings": run_bindings, "pair_order": data["pair_order"], "frame_count": 121,
            "sample_index_sha256": index_sha, "source_v1_metadata_sha256": data["source_v1_metadata_sha256"],
            "sample_metadata_sha256": data["sample_metadata_sha256"], "layout": layout,
            "regions": regions, "frames": frames}


def font(size):
    for candidate in ("C:/Windows/Fonts/msyh.ttc", "C:/Windows/Fonts/simhei.ttf", "C:/Windows/Fonts/arial.ttf"):
        if Path(candidate).is_file():
            return ImageFont.truetype(candidate, size=size)
    return ImageFont.load_default(size=size)


def checker(width, height, square=16):
    im = Image.new("RGB", (width, height), (232, 230, 237))
    draw = ImageDraw.Draw(im)
    for y in range(0, height, square):
        for x in range(0, width, square):
            if ((x // square) + (y // square)) % 2:
                draw.rectangle((x, y, x + square - 1, y + square - 1), fill=(207, 204, 217))
    return im


def union_bbox(original, corrected, margin=8):
    bbox = ImageChops.lighter(original.getchannel("A"), corrected.getchannel("A")).getbbox()
    if not bbox:
        return (0, 0, original.width, original.height)
    return (max(0, bbox[0] - margin), max(0, bbox[1] - margin), min(original.width, bbox[2] + margin), min(original.height, bbox[3] + margin))


def render_pair(original, corrected, bbox):
    half_w, half_h = 220, 374
    panels = []
    for rgba in (original, corrected):
        thumb = ImageOps.contain(rgba.crop(bbox), (half_w - 12, half_h - 12), Image.Resampling.LANCZOS)
        bg = checker(half_w, half_h)
        bg.paste(thumb, ((half_w - thumb.width) // 2, (half_h - thumb.height) // 2), thumb.getchannel("A"))
        panels.append(bg)
    result = Image.new("RGB", (half_w * 2 + 4, half_h), (255, 255, 255))
    result.paste(panels[0], (0, 0))
    result.paste(panels[1], (half_w + 4, 0))
    return result


HTML_TEMPLATE = r'''<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>丽兹 · 局部校色样片 v1</title>
<style>
:root{color-scheme:light;--ink:#30293e;--muted:#756a83;--purple:#6c448b;--line:#dcd3e5;--paper:#fbf9fd}*{box-sizing:border-box}body{margin:0;background:var(--paper);color:var(--ink);font:16px/1.65 "Microsoft YaHei",system-ui,sans-serif}main{max-width:1320px;padding:32px 24px 60px;margin:auto}h1{font-size:30px;line-height:1.25;margin:8px 0}h2{font-size:22px;margin:0}p{margin:10px 0}.eyebrow{color:var(--purple);font-size:13px;letter-spacing:.12em}.lead{max-width:880px;color:var(--muted)}a{color:var(--purple)}.notice{border:1px solid #decce9;background:#f0e7f6;padding:14px 18px;border-radius:12px}.reference{margin:22px 0 30px}.reference img{width:100%;height:auto;background:white;border:1px solid var(--line);border-radius:12px}.reference summary{cursor:pointer;font-weight:bold;margin-bottom:10px}.nav{display:flex;flex-wrap:wrap;gap:10px;margin:22px 0}.nav a,.button,button,select{border:1px solid var(--line);border-radius:8px;background:white;padding:8px 12px;font:inherit;text-decoration:none;color:var(--ink);cursor:pointer}button:hover,.nav a:hover{background:#f0e7f6}button:disabled{opacity:.4;cursor:default}.clip{scroll-margin-top:14px;background:white;border:1px solid var(--line);border-radius:16px;padding:22px;margin:26px 0}.clip-head{display:flex;justify-content:space-between;align-items:baseline;gap:12px;flex-wrap:wrap}.muted{color:var(--muted);font-size:14px}.chip{font-size:12px;padding:4px 9px;border-radius:999px;background:#f0e7f6;color:var(--purple)}.video-wrap{background:#eeeaf2;border-radius:10px;margin-top:16px;overflow:hidden}.video-wrap video{display:block;width:100%;max-height:680px}.video-frame-readout{padding:10px 14px;margin-top:8px;border:1px solid var(--line);border-radius:8px;background:#f0e7f6;font-size:18px;font-weight:600;line-height:1.5;font-variant-numeric:tabular-nums}.controls{display:flex;flex-wrap:wrap;align-items:center;gap:8px;margin:16px 0 8px}.controls input[type=range]{flex:1;min-width:160px;accent-color:var(--purple)}.frame-readout{min-width:158px;font-variant-numeric:tabular-nums}.pair{display:grid;grid-template-columns:1fr 1fr;gap:14px}.pane{min-width:0}.pane-title{display:flex;justify-content:space-between;gap:8px;margin:6px 0;font-size:14px}.checker{background-color:#e8e6ed;background-image:linear-gradient(45deg,#cfccd9 25%,transparent 25%),linear-gradient(-45deg,#cfccd9 25%,transparent 25%),linear-gradient(45deg,transparent 75%,#cfccd9 75%),linear-gradient(-45deg,transparent 75%,#cfccd9 75%);background-size:24px 24px;background-position:0 0,0 12px,12px -12px,-12px 0;border:1px solid var(--line);border-radius:10px;overflow:hidden}.checker canvas{width:100%;height:auto;display:block;object-fit:contain;cursor:zoom-in;aspect-ratio:3/2}.notes{font-size:14px;color:var(--muted);margin:10px 0 0;padding-left:20px}.files{display:flex;flex-wrap:wrap;gap:12px;font-size:14px;margin:14px 0 0}.sheets,.waist-sheets,.boundary-sheets{margin-top:14px}.sheets summary,.waist-sheets summary,.boundary-sheets summary{cursor:pointer;color:var(--purple)}.sheets a,.waist-sheets a,.boundary-sheets a{display:inline-block;margin:5px 12px 0 0}.waist-sheets,.boundary-sheets{padding-top:12px;border-top:1px solid var(--line)}.error{color:#ad2434;white-space:pre-wrap}.loading{color:var(--muted);font-size:13px;min-height:22px}.dialog{width:min(1280px,96vw);max-height:96vh;border:1px solid var(--line);border-radius:14px;padding:16px}.dialog::backdrop{background:#20182eb0}.dialog header{display:flex;justify-content:space-between;gap:14px;align-items:center;margin-bottom:10px}.dialog img{display:block;width:100%;max-height:80vh;object-fit:contain}.footnote{font-size:13px;color:var(--muted)}@media(max-width:700px){main{padding:22px 12px 40px}h1{font-size:25px}.clip{padding:14px}.pair{gap:8px}.pane-title{flex-wrap:wrap}.frame-readout{min-width:140px;font-size:14px}.controls button,.controls select{font-size:14px;padding:6px 9px}.dialog{padding:10px}}
</style></head><body><main>
<div class="eyebrow">LIZ · COLOUR STUDY · V1</div><h1>局部校色样片</h1>
<p class="lead">以原始四视图为配色依据，先检查三段动画的头发、上衣、白裙、手套与异色靴。下方可以播放同帧对照，也可以逐帧查看并放大局部。</p>
<p class="notice">这是待你确认的样片。原素材保留，校色结果另存；本页不替换主素材库。局部校色保留原有动作、明暗、轮廓与透明度，已有的衣纹、形状、裁切与遮挡差异仍须单独判断。</p>
<details class="reference" open><summary>原始四视图 · 点击图像放大</summary><a id="reference-link" target="_blank"><img id="reference-image" alt="丽兹原始四视图"></a><p class="footnote">异色靴按人物腿部身份跟随动作：人物右腿为棕靴，左腿为蓝靴。头发保留由紫色向浅蓝紫发梢的变化，白裙保留冷色阴影。</p></details>
<nav class="nav" id="nav" aria-label="选择样片"></nav><div id="clips"></div>
<p class="footnote">“局部放大”只改变审阅视窗，两版使用同一裁切范围；不修改交付 PNG。键盘左/右键可在当前样片内切换帧。逐帧联系页包含全部原/校色同号帧。</p>
</main><dialog class="dialog" id="zoom-dialog"><header><strong id="zoom-title"></strong><button id="zoom-close">关闭</button></header><div class="checker"><canvas id="zoom-image" width="1800" height="1200" aria-label="放大审阅"></canvas></div></dialog>
<script id="sample-data" type="application/json">__DATA__</script>
<script>
'use strict';
const data=JSON.parse(document.getElementById('sample-data').textContent);
const originalLabel=data.version>=3?`白裙样片 v${data.version-1}`:'原透明帧';
const correctedLabel=data.version===4?'局部边界矫正样片 v4':data.version===3?'连续边界与褶皱样片 v3':data.version===2?'白裙修正版 v2':'局部校色帧';
const comparisonLabel=data.version>=3?`视频左侧 v${data.version-1} / 右侧 v${data.version}`:'视频左侧原版 / 右侧校色';
const waistLabel=`左：v1 / 右：v${data.version}`;
const escapeHTML=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const frameName=n=>'frame_'+String(n).padStart(6,'0')+'.png';
const urlPath=s=>String(s).split('/').map(encodeURIComponent).join('/');
const loadImage=src=>new Promise((resolve,reject)=>{const im=new Image();im.onload=()=>resolve(im);im.onerror=()=>reject(new Error('无法载入 '+src));im.src=src});
document.getElementById('reference-link').href=urlPath(data.reference);
document.getElementById('reference-image').src=urlPath(data.reference);
const dialog=document.getElementById('zoom-dialog');document.getElementById('zoom-close').onclick=()=>dialog.close();dialog.addEventListener('click',e=>{if(e.target===dialog)dialog.close()});
let active=null;
function cropFor(images,mode,box){if(mode==='canvas')return [0,0,images[0].width,images[0].height];const w=box[2]-box[0],h=box[3]-box[1];const ranges={person:[0,1],hair:[0,.35],upper:[.17,.52],skirt:[.37,.81],boots:[.69,1]};const r=ranges[mode]??ranges.person;let x=box[0]-8,y=box[1]+h*r[0]-8,ww=w+16,hh=h*(r[1]-r[0])+16;const aspect=1.5;if(ww/hh<aspect){x-=(hh*aspect-ww)/2;ww=hh*aspect}else{y-=(ww/aspect-hh)/2;hh=ww/aspect}return [x,y,ww,hh]}
function drawViewport(canvas,im,crop){const ct=canvas.getContext('2d');ct.clearRect(0,0,canvas.width,canvas.height);ct.imageSmoothingEnabled=true;ct.imageSmoothingQuality='high';const scale=Math.min(canvas.width/crop[2],canvas.height/crop[3]),w=crop[2]*scale,h=crop[3]*scale;ct.drawImage(im,...crop,(canvas.width-w)/2,(canvas.height-h)/2,w,h)}
function attachVideoFrameReadout(video,readout,clip){
 const pts=(clip.sourcePTS??clip.frames.map(f=>Number(f.time_sec))).map(Number);
 const usesFrames=typeof video.requestVideoFrameCallback==='function';
 let callbackId=null,callbackCount=0;
 function frameAt(mediaTime){let lo=0,hi=pts.length;while(lo<hi){const mid=(lo+hi)>>1;if(pts[mid]<=mediaTime+.0006)lo=mid+1;else hi=mid;}return Math.max(1,Math.min(pts.length,lo));}
 function paint(mediaTime,method){if(!Number.isFinite(mediaTime))return;const n=frameAt(mediaTime);readout.textContent=`${clip.id} · 当前视频帧 #${String(n).padStart(3,'0')} / ${clip.frame_count} · ${mediaTime.toFixed(3)} 秒`;readout.dataset.clipId=clip.id;readout.dataset.videoFrame=String(n);readout.dataset.mediaTime=String(mediaTime);readout.dataset.updateMethod=method;readout.dataset.callbackCount=String(callbackCount);readout.dataset.paused=String(video.paused);}
 function queueFrame(){if(!usesFrames||callbackId!==null)return;callbackId=video.requestVideoFrameCallback((now,metadata)=>{callbackId=null;callbackCount++;paint(metadata.mediaTime,'requestVideoFrameCallback');queueFrame();});}
 for(const type of ['loadedmetadata','seeked','timeupdate','pause','ended'])video.addEventListener(type,()=>{if(!usesFrames||video.paused)paint(video.currentTime,type);queueFrame();});
 video.addEventListener('playing',queueFrame);
 readout.dataset.frameCallbackSupported=String(usesFrames);
 paint(video.currentTime,'initial');queueFrame();
}
for(const clip of data.clips){
 const card=document.createElement('section');card.className='clip';card.id=clip.id;
 card.innerHTML=`<div class="clip-head"><h2>${escapeHTML(clip.id)} · ${escapeHTML(clip.short_name)}</h2><span class="chip">待确认样片 · ${clip.frame_count} 帧</span></div><p class="muted">${Number(clip.duration_sec).toFixed(2)} 秒 · ${comparisonLabel}</p><div class="video-wrap"><video controls preload="metadata" playsinline src="${urlPath(clip.comparison_video)}" aria-label="${escapeHTML(clip.id)} 同帧视频对照"></video></div>${data.version>=4?'<div class="video-frame-readout" role="status" aria-live="off" aria-label="当前视频片段和播放帧号"></div>':''}<div class="controls"><button class="prev" aria-label="上一帧">← 前一帧</button><input class="slider" type="range" min="1" max="${clip.frame_count}" value="1" aria-label="${escapeHTML(clip.id)} 帧号"><button class="next" aria-label="下一帧">后一帧 →</button><span class="frame-readout"></span><label>查看 <select class="region"><option value="canvas">共同画布</option><option value="person" selected>完整人物</option><option value="hair">头发 / 脸</option><option value="upper">上衣 / 手套</option><option value="skirt">裙摆</option><option value="boots">靴</option></select></label></div><div class="pair"><div class="pane"><div class="pane-title"><strong>${originalLabel}</strong><a class="original-link" target="_blank">打开 PNG ↗</a></div><div class="checker"><canvas class="original" width="900" height="600" aria-label="${escapeHTML(originalLabel)}，点击放大"></canvas></div></div><div class="pane"><div class="pane-title"><strong>${correctedLabel}</strong><a class="corrected-link" target="_blank">打开 PNG ↗</a></div><div class="checker"><canvas class="corrected" width="900" height="600" aria-label="${escapeHTML(correctedLabel)}，点击放大"></canvas></div></div></div><div class="loading" role="status"></div><ul class="notes">${(clip.notes??[]).map(n=>'<li>'+escapeHTML(typeof n==='string'?n:JSON.stringify(n))+'</li>').join('')}</ul><div class="files"><a href="${urlPath(clip.alpha_video)}" target="_blank">透明 WebM</a><a href="${urlPath(clip.rgba_directory+'/metadata.json')}" target="_blank">校色记录</a></div><details class="sheets"><summary>全部逐帧对照 · ${clip.review_pages.length} 页</summary>${clip.review_pages.map((p,i)=>`<a target="_blank" href="${urlPath(p.path)}">第 ${i+1} 页（${p.start_frame}–${p.end_frame}）</a>`).join('')}</details>`;
 const waistPages=clip.waist_review_pages??[];
 const boundaryReview=clip.boundary_review;
 if(boundaryReview){for(const region of ['upper','lower']){const pages=boundaryReview.regions[region].pages,label=region==='upper'?'腰尖、衣摆与双袖口':'膝、后裙与靴上缘';const detail=document.createElement('details');detail.className='boundary-sheets';detail.dataset.boundaryRegion=region;detail.innerHTML=`<summary>高清边界全帧 · ${label} · ${pages.length} 页（左 v1 / 右 v${data.version}）</summary>${pages.map((p,i)=>`<a target="_blank" href="${urlPath(p.path)}">第 ${i+1} 页（${p.start_frame}–${p.end_frame}）</a>`).join('')}`;card.append(detail);}}
 if(waistPages.length){const waist=document.createElement('details');waist.className='waist-sheets';waist.innerHTML=`<summary>腰部全帧对照 · ${waistPages.length} 页（${waistLabel}）</summary>${waistPages.map((p,i)=>`<a target="_blank" href="${urlPath(p.path)}">第 ${i+1} 页（${p.start_frame}–${p.end_frame}）</a>`).join('')}`;card.append(waist);}
 document.getElementById('clips').append(card);const a=document.createElement('a');a.href='#'+clip.id;a.textContent=clip.id+' '+clip.short_name;document.getElementById('nav').append(a);
 const video=card.querySelector('video'),videoReadout=card.querySelector('.video-frame-readout');if(videoReadout)attachVideoFrameReadout(video,videoReadout,clip);
 const slider=card.querySelector('.slider'),region=card.querySelector('.region'),canvases=[card.querySelector('.original'),card.querySelector('.corrected')],status=card.querySelector('.loading');let revision=0,currentImages=null;
 async function update(){active=card;currentImages=null;card.dataset.loaded='false';canvases.forEach(c=>c.getContext('2d').clearRect(0,0,c.width,c.height));const rev=++revision,n=Number(slider.value),frame=clip.frames[n-1];card.querySelector('.frame-readout').textContent=`#${String(n).padStart(3,'0')} / ${clip.frame_count} · ${Number(frame.time_sec).toFixed(3)}s`;card.querySelector('.prev').disabled=n===1;card.querySelector('.next').disabled=n===clip.frame_count;const urls=[clip.original_rgba_directory+'/'+frameName(n),clip.rgba_directory+'/'+frameName(n)].map(urlPath);card.querySelector('.original-link').href=urls[0];card.querySelector('.corrected-link').href=urls[1];status.textContent='载入同号帧…';status.className='loading';try{const images=await Promise.all(urls.map(loadImage));if(rev!==revision)return;if(images[0].width!==images[1].width||images[0].height!==images[1].height)throw new Error('两版画布尺寸不一致');currentImages=images;const crop=cropFor(images,region.value,frame.review_crop_bbox);canvases.forEach((c,i)=>drawViewport(c,images[i],crop));card.dataset.currentFrame=n;card.dataset.loaded='true';status.textContent='同号帧已载入 · 点击图像放大';}catch(e){if(rev!==revision)return;card.dataset.loaded='false';status.textContent=e.message;status.className='loading error';}}
 slider.addEventListener('input',update);region.addEventListener('change',update);card.querySelector('.prev').onclick=()=>{slider.value=Math.max(1,Number(slider.value)-1);update()};card.querySelector('.next').onclick=()=>{slider.value=Math.min(clip.frame_count,Number(slider.value)+1);update()};card.addEventListener('pointerdown',()=>active=card);
 canvases.forEach((c,i)=>c.onclick=()=>{if(!currentImages)return;document.getElementById('zoom-title').textContent=`${clip.id} 第 ${slider.value} 帧 · ${i?correctedLabel:originalLabel} · ${region.options[region.selectedIndex].text}`;drawViewport(document.getElementById('zoom-image'),currentImages[i],cropFor(currentImages,region.value,clip.frames[Number(slider.value)-1].review_crop_bbox));dialog.showModal()});
 update();
}
document.addEventListener('keydown',e=>{if(!active||dialog.open||!['ArrowLeft','ArrowRight'].includes(e.key)||['SELECT','INPUT','VIDEO'].includes(document.activeElement.tagName))return;e.preventDefault();active.querySelector(e.key==='ArrowLeft'?'.prev':'.next').click()});
</script></body></html>'''


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--library", type=Path, default=Path("丽兹素材库"))
    ap.add_argument("--sample-dir", default="校色样片/v1", help="Directory relative to --library")
    ap.add_argument("--html-only", action="store_true", help="Reuse previously built, current contact-sheet manifest")
    args = ap.parse_args()
    library = args.library.resolve()
    sample = local_path(library, args.sample_dir, "dir")
    index_path = sample / "样片索引.json"
    source = read_json(index_path)
    if source.get("version") not in (1, 2, 3, 4) or source.get("status") != "sample_pending_user_confirmation":
        raise ValueError("Expected version 1, 2, 3 or 4 pending-confirmation sample index")
    revision = source["version"]
    clips = source["clips"]
    if tuple(c["id"] for c in clips) != EXPECTED_IDS:
        raise ValueError(f"Expected samples in order {EXPECTED_IDS}")
    waist_clips = {}
    if revision >= 2:
        waist_manifest = read_json(sample / "审阅" / "腰部manifest.json")
        if waist_manifest.get("version") != revision or waist_manifest.get("pair_order") != f"left v1, right v{revision}":
            raise ValueError(f"Expected version {revision} waist-review pairs: left v1, right v{revision}")
        if tuple(c["id"] for c in waist_manifest["clips"]) != EXPECTED_IDS:
            raise ValueError(f"Expected waist-review samples in order {EXPECTED_IDS}")
        waist_clips = {c["id"]: c for c in waist_manifest["clips"]}
    reference = local_path(sample, source["reference"])
    report = {"version": 1, "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "status": "complete_contact_sheets_manual_review_pending", "sample_index_sha256": digest(index_path), "reference_sha256": digest(reference), "pairs_per_page": PAIRS_PER_PAGE, "pair_order": "left original, right colour-corrected", "crop_method": "same union alpha bbox with 8px margin; review-only contain scaling", "clips": []}
    if revision >= 3:
        report.update(version=revision, pair_order=f"left v{revision-1}, right v{revision}")
    fonts = (font(26), font(16), font(17))
    for clip in clips:
        clip_id = clip["id"]
        count = int(clip["frame_count"])
        if count != 121 or len(clip["frames"]) != count or [f["frame"] for f in clip["frames"]] != list(range(1, count + 1)):
            raise ValueError(f"Incomplete or unordered frame records: {clip_id}")
        original_dir = ((library / "校色样片" / f"v{revision-1}") if revision >= 3 else library) / "人物透明序列" / clip_id
        clip["sourcePTS"] = [float(f["time_sec"]) for f in clip["frames"]]
        if not all(b > a for a, b in zip(clip["sourcePTS"], clip["sourcePTS"][1:])):
            raise ValueError(f"Expected increasing source PTS: {clip_id}")
        new_dir = local_path(sample, clip["rgba_directory"], "dir")
        meta_path = new_dir / "metadata.json"
        if not meta_path.is_file():
            raise ValueError(f"Missing new metadata: {clip_id}")
        for field in ("alpha_video", "comparison_video"):
            local_path(sample, clip[field])
        relative_original = Path(os.path.relpath(original_dir, sample)).as_posix()
        clip["original_rgba_directory"] = relative_original
        dest = sample / "审阅" / "全帧对照" / clip_id
        dest.mkdir(parents=True, exist_ok=True)
        record = {"id": clip_id, "frame_count": count, "metadata_sha256": digest(meta_path), "original_metadata_sha256": digest(original_dir / "metadata.json"), "pages": [], "frames": []}
        if args.html_only:
            existing = read_json(sample / "审阅" / "manifest.json")
            old = next(r for r in existing["clips"] if r["id"] == clip_id)
            if existing["sample_index_sha256"] != report["sample_index_sha256"] or old["metadata_sha256"] != record["metadata_sha256"] or old["original_metadata_sha256"] != record["original_metadata_sha256"]:
                raise ValueError("Contact-sheet manifest is stale; rebuild without --html-only")
            for reviewed in old["frames"]:
                name = f"frame_{reviewed['frame']:06d}.png"
                if digest(original_dir / name) != reviewed["original_sha256"] or digest(new_dir / name) != reviewed["corrected_sha256"]:
                    raise ValueError(f"Contact-sheet frame changed: {clip_id} #{reviewed['frame']}")
            for page in old["pages"]:
                if digest(local_path(sample, page["path"])) != page["sha256"]:
                    raise ValueError(f"Contact-sheet page changed: {page['path']}")
            record = old
        else:
            page_count = math.ceil(count / PAIRS_PER_PAGE)
            for page_index in range(page_count):
                start = page_index * PAIRS_PER_PAGE + 1
                end = min(count, start + PAIRS_PER_PAGE - 1)
                sheet = Image.new("RGB", (1400, 1742), (250, 248, 252))
                draw = ImageDraw.Draw(sheet)
                draw.text((18, 12), f"{clip_id}  {clip['short_name']}  ·  同帧校色对照  {page_index + 1}/{page_count}", font=fonts[0], fill=(54, 42, 66))
                pair_label = f"每对左侧：v{revision-1} 白裙样片   /   右侧：v{revision} 修正样片。" if revision >= 3 else "每对左侧：原透明帧   /   右侧：校色帧。"
                draw.text((18, 52), pair_label + "统一裁切与审阅缩放；PNG 内容、动作和画布不受审阅图缩放影响。", font=fonts[1], fill=(100, 85, 114))
                for slot, n in enumerate(range(start, end + 1)):
                    name = f"frame_{n:06d}.png"
                    old_path, new_path = original_dir / name, new_dir / name
                    with Image.open(old_path) as old_im, Image.open(new_path) as new_im:
                        if old_im.mode != "RGBA" or new_im.mode != "RGBA" or old_im.size != new_im.size:
                            raise ValueError(f"Expected equal RGBA canvases: {clip_id} #{n}")
                        old_rgba, new_rgba = old_im.copy(), new_im.copy()
                    if old_rgba.getchannel("A").tobytes() != new_rgba.getchannel("A").tobytes():
                        raise ValueError(f"Colour sample changes alpha: {clip_id} #{n}")
                    bbox = union_bbox(old_rgba, new_rgba)
                    x, y = 18 + (slot % 3) * 461, 84 + (slot // 3) * 411
                    draw.text((x, y), f"#{n:06d}   {float(clip['frames'][n-1]['time_sec']):.3f}s", font=fonts[2], fill=(61, 45, 75))
                    sheet.paste(render_pair(old_rgba, new_rgba, bbox), (x, y + 28))
                    record["frames"].append({"frame": n, "original_sha256": digest(old_path), "corrected_sha256": digest(new_path), "review_crop_bbox": list(bbox), "page": page_index + 1})
                path = dest / f"page_{page_index+1:03d}.jpg"
                sheet.save(path, "JPEG", quality=95, subsampling=0)
                record["pages"].append({"page": page_index + 1, "start_frame": start, "end_frame": end, "frame_count": end-start+1, "path": path.relative_to(sample).as_posix(), "sha256": digest(path)})
            print(f"{clip_id}: {count} checked RGBA pairs, {page_count} complete contact sheets", flush=True)
        clip["review_pages"] = record["pages"]
        if revision == 4:
            boundary = load_boundary_review(library, sample, clip_id, report["sample_index_sha256"], revision)
            if boundary:
                clip["boundary_review"] = boundary
                record["boundary_review"] = boundary
        if clip_id in waist_clips:
            waist_record = waist_clips[clip_id]
            if waist_record["frame_count"] != count or len(waist_record["pages"]) != math.ceil(count / PAIRS_PER_PAGE):
                raise ValueError(f"Incomplete waist-review pages: {clip_id}")
            for page in waist_record["pages"]:
                if digest(local_path(sample, page["path"])) != page["sha256"]:
                    raise ValueError(f"Waist-review page changed: {page['path']}")
            clip["waist_review_pages"] = waist_record["pages"]
        for frame, reviewed in zip(clip["frames"], record["frames"]):
            frame["review_crop_bbox"] = reviewed["review_crop_bbox"]
        report["clips"].append(record)
    if not args.html_only:
        report["frame_pair_count"] = sum(c["frame_count"] for c in report["clips"])
        report["page_count"] = sum(len(c["pages"]) for c in report["clips"])
        write_json(sample / "审阅" / "manifest.json", report)
    payload = json.dumps(source, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c").replace("\u2028", "\\u2028").replace("\u2029", "\\u2029")
    output = sample / "index.html"
    template = HTML_TEMPLATE
    if revision >= 2:
        title = {2: '白裙修正版样片 v2', 3: '连续边界与褶皱样片 v3', 4: '局部边界矫正样片 v4'}[revision]
        template = template.replace('局部校色样片 v1', title).replace('COLOUR STUDY · V1', f'COLOUR STUDY · V{revision}')
        template = template.replace('<h1>局部校色样片</h1>', f'<h1>{title}</h1>')
        template = template.replace('原有动作、明暗、轮廓与透明度', '原有动作、轮廓与透明度；裙面明度按四视图调整')
    if revision == 3:
        template = template.replace('以原始四视图为配色依据，先检查三段动画的头发、上衣、白裙、手套与异色靴。下方可以播放同帧对照，也可以逐帧查看并放大局部。', '本轮修正白裙的逐帧边界与褶皱明暗。整身和视频对照为左 v2、右 v3；腰部近景为左 v1、右 v3，便于核对上衣与裙子的分界。下方可以播放同帧对照，也可以逐帧查看并放大局部。')
    if revision == 4:
        template = template.replace('以原始四视图为配色依据，先检查三段动画的头发、上衣、白裙、手套与异色靴。下方可以播放同帧对照，也可以逐帧查看并放大局部。', '本轮修正袖口、腰线、裙边与靴口的局部边界。整身和视频对照为左 v3、右 v4；腰部近景为左 v1、右 v4。视频下方显示片段编号与当前视频帧号，逐帧 PNG 查看器可独立检查任意帧。')
    output.write_text(template.replace("__DATA__", payload), encoding="utf-8")
    print(f"Offline sample review page: {output}", flush=True)


if __name__ == "__main__":
    main()
