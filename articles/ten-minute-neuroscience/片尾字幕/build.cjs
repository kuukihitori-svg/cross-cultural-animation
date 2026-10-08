const fs=require('fs'),path=require('path'),{spawn}=require('child_process');
const {chromium}=require('C:/Users/24985/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/playwright');
const {pathToFileURL}=require('url');
const root=__dirname,parent=path.dirname(root);
const ffmpeg='D:/文嗡嗡嗡/跨文化动画/.venv/Lib/site-packages/imageio_ffmpeg/binaries/ffmpeg-win-x86_64-v7.1.exe';
const esc=s=>String(s).replace(/[&<>]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;'}[c]));
const md=fs.readFileSync(path.join(parent,'十分钟讲述与对白.md'),'utf8');
const refs=[...md.matchAll(/^- \*\*([^｜]+)｜([^*]+)\*\* (.+?)\. \*(.+?)\*\. ([^\n]+)$/gm)].map(m=>{
 const author=m[3].replace(/ and others/g,' et al.').replace(/ and /g,'; ').replace(/\.+$/,'');
 const journal=m[5].split('. DOI:')[0].split('. [论文来源]')[0];
 const doi=m[5].match(/DOI: \[([^\]]+)\]/)?.[1];
 const url=m[5].match(/\[论文来源\]\(([^)]+)\)/)?.[1];
 const year=m[2].match(/(\d{4})(?:卷期)?$/)?.[1]||m[2];
 return {id:m[1],author,title:m[4],journal,year,doi,url};
});
const assets=JSON.parse(fs.readFileSync(path.join(parent,'image-sources.json'),'utf8'));
const groups=new Map();for(const a of assets){if(!groups.has(a.doi))groups.set(a.doi,{...a,figures:[]});groups.get(a.doi).figures.push(a.figure)}
groups.get('10.1371/journal.pbio.3002158').figures=['Figures 1–3'];
const blocks=[];const text=[];
function heading(ja,en){blocks.push(`<h2>${esc(ja)}<span>${esc(en)}</span></h2>`);text.push('\n'+ja+'（'+en+'）');}
function row(lines,cls='entry'){blocks.push(`<div class="${cls}">${lines.map((s,i)=>`<div${i?' class="sub"':''}>${esc(s)}</div>`).join('')}</div>`);text.push(...lines,'');}
heading('出演','Cast');
row(['ララ.レイ 役','张蕾（rax Chan）'],'cast');
row(['シャア.フロンタル 役','周泽彤（Nagisa Mahiro）'],'cast');
heading('脚本','Screenplay');row(['张蕾（rax Chan）','周泽彤（Nagisa Mahiro）'],'names');
heading('シリーズ構成','Series Composition');row(['周泽彤（Nagisa Mahiro）'],'names');
heading('参考文献','References');
refs.forEach((r,i)=>row([`${i+1}）${r.author}．`,r.title+'.',`${r.journal.replace(/\.$/,'')}. ${r.year}.`,r.doi?'DOI: '+r.doi:r.url]));
heading('ご視聴ありがとうございました','Thank you for watching');
const css=`@font-face{font-family:JP;src:url('file:///C:/Windows/Fonts/YuGothM.ttc')}@font-face{font-family:CN;src:url('file:///C:/Windows/Fonts/msyh.ttc')}*{box-sizing:border-box}html,body{margin:0;background:#000;color:#eee}body{width:1920px;font-family:JP,CN,sans-serif}main{width:1480px;margin:auto;padding:1180px 0 1080px;text-align:center}h2{font-size:52px;font-weight:500;letter-spacing:5px;margin:160px 0 68px;line-height:1.6}h2 span{display:block;font-family:Arial,sans-serif;font-size:25px;letter-spacing:4px;color:#b9b9b9;margin-top:8px}.entry{font-size:32px;line-height:1.7;margin:0 0 56px;overflow-wrap:anywhere}.entry .sub{font-size:30px;color:#dedede}.cast{font-size:42px;line-height:1.9;margin-bottom:85px}.cast .sub,.names{font-size:49px;line-height:1.9}.names{margin-bottom:70px}h2:first-child{margin-top:0}`;
fs.writeFileSync(path.join(root,'片尾字幕.html'),`<!doctype html><html lang="ja"><meta charset="utf-8"><title>エンドクレジット</title><style>${css}</style><main>${blocks.join('')}</main></html>`);
fs.writeFileSync(path.join(root,'片尾字幕_日文.txt'),text.join('\n'));
fs.writeFileSync(path.join(root,'references.json'),JSON.stringify(refs,null,2));
(async()=>{
const browser=await chromium.launch({headless:true,executablePath:'C:/Program Files/Google/Chrome/Application/chrome.exe'});
const page=await browser.newPage({viewport:{width:1920,height:1080},deviceScaleFactor:1});
await page.goto(pathToFileURL(path.join(root,'片尾字幕.html')).href);await page.evaluate(()=>document.fonts.ready);
const size=await page.evaluate(()=>({height:document.documentElement.scrollHeight,width:document.documentElement.scrollWidth}));
if(size.width!==1920)throw Error('Horizontal overflow');
await page.screenshot({path:path.join(root,'字幕长图.png'),fullPage:true});
await browser.close();
const speed=90,fps=30,duration=Math.ceil((size.height-1080)/speed)+2;
const meta={width:1920,height:1080,fps,duration_seconds:duration,speed_px_per_second:speed,reference_count:refs.length,background:'black',audio:'none',credits_height:size.height,cast:['ララ.レイ：张蕾（rax Chan）','シャア.フロンタル：周泽彤（Nagisa Mahiro）']};
fs.writeFileSync(path.join(root,'制作参数.json'),JSON.stringify(meta,null,2));console.log(JSON.stringify(meta));
const filter=`pad=1920:ceil(ih/2)*2:0:0:black,crop=1920:1080:0:'min(n*3,ih-1080)'`;
const args=['-hide_banner','-y','-loop','1','-framerate','30','-i',path.join(root,'字幕长图.png'),'-vf',filter,'-t',String(duration),'-an','-c:v','libx264','-preset','veryfast','-crf','19','-pix_fmt','yuv420p','-movflags','+faststart','-threads','4',path.join(root,'片尾字幕_横屏滚动_1080p.mp4')];
const proc=spawn(ffmpeg,args,{windowsHide:true,stdio:['ignore','ignore','pipe']});let log='';proc.stderr.on('data',d=>{log+=d.toString()});
await new Promise((res,rej)=>{proc.on('error',rej);proc.on('close',c=>c===0?res():rej(Error(log.slice(-3000))))});fs.writeFileSync(path.join(root,'render.log'),log);console.log('Video complete');
})().catch(e=>{console.error(e);process.exitCode=1});
