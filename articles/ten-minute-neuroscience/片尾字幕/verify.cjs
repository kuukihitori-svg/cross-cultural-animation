const {chromium}=require('C:/Users/24985/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/playwright');
const fs=require('fs'),path=require('path'),{pathToFileURL}=require('url');
(async()=>{
 const text=fs.readFileSync(path.join(__dirname,'片尾字幕_日文.txt'),'utf8');
 if(!text.includes('シャア.フロンタル')||text.includes('夏亚')||text.includes('Permissions Pending')||text.includes('図版・画像の出典'))throw Error('Credit text mismatch');
 const b=await chromium.launch({headless:true,executablePath:'C:/Program Files/Google/Chrome/Application/chrome.exe'});
 const p=await b.newPage({viewport:{width:1400,height:1000}});
 await p.goto(pathToFileURL(path.join(__dirname,'index.html')).href);
 await p.waitForFunction(()=>document.querySelector('video').readyState>=1);
 const meta=await p.evaluate(()=>{const v=document.querySelector('video');return {duration:v.duration,width:v.videoWidth,height:v.videoHeight}});
 for(const t of [12,60,112]){
  await p.evaluate(t=>new Promise(r=>{const v=document.querySelector('video');v.addEventListener('seeked',r,{once:true});v.currentTime=t}),t);
  await p.locator('video').screenshot({path:path.join(__dirname,`核对帧_${t}.png`)});
 }
 await b.close();
 if(meta.width!==1920||meta.height!==1080||Math.abs(meta.duration-122)>0.1)throw Error('Video metadata mismatch');
 fs.writeFileSync(path.join(__dirname,'验证结果.json'),JSON.stringify({...meta,seek_checks:[12,60,112],credits_verified:true},null,2));
 console.log(JSON.stringify(meta));
})().catch(e=>{console.error(e);process.exitCode=1});
