const fs = require("fs");
const path = require("path");
const crypto = require("crypto");
const {pathToFileURL} = require("url");
const {chromium} = require("C:/Users/24985/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/playwright");
const sharp = require("C:/Users/24985/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/sharp");
(async()=>{
 const root=__dirname;
 const dialogue=JSON.parse(fs.readFileSync(path.join(root,"dialogue.json"),"utf8"));
 const manifest=JSON.parse(fs.readFileSync(path.join(root,"image-sources.json"),"utf8"));
 const browser=await chromium.launch({headless:true,executablePath:"C:/Program Files/Google/Chrome/Application/chrome.exe"});
 const page=await browser.newPage({viewport:{width:1360,height:1000},deviceScaleFactor:1});
 const errors=[];page.on("pageerror",e=>errors.push(e.message));
 await page.goto(pathToFileURL(path.join(root,"index.html")).href);
 await page.waitForLoadState("load");await page.evaluate(()=>document.fonts.ready);
 const zh=await page.evaluate(()=>({
  sections:document.querySelectorAll(".chapter").length,
  images:[...document.images].map(i=>({src:i.getAttribute("src"),ok:i.complete&&i.naturalWidth>0,width:i.naturalWidth,height:i.naturalHeight})),
  overflow:document.documentElement.scrollWidth>innerWidth,
  lines:document.querySelectorAll('.line:not([hidden])').length,
  unwantedName:/\bdots\b/i.test(document.querySelector("main").innerText)
 }));
 await page.screenshot({path:path.join(root,"预览.png"),fullPage:false});
 await page.locator("#part-3").scrollIntoViewIfNeeded();
 await page.screenshot({path:path.join(root,"预览-细胞研究.png"),fullPage:false});
 await page.locator('[data-select="ja"]').click();
 const ja=await page.evaluate(()=>({lang:document.documentElement.lang,lines:document.querySelectorAll('.line:not([hidden])').length,hiddenZh:[...document.querySelectorAll('[data-lang="zh"]')].every(e=>e.hidden)}));
 await page.locator("#part-8").scrollIntoViewIfNeeded();
 await page.screenshot({path:path.join(root,"预览-日文.png"),fullPage:false});
 await page.locator("#part-9").scrollIntoViewIfNeeded();
 await page.screenshot({path:path.join(root,"预览-模型研究.png"),fullPage:false});
 await page.locator('[data-reference="C01"]').first().click();
 const referenceOpened=await page.locator("#references").evaluate(el=>el.open);
 await page.setViewportSize({width:390,height:844});
 await page.goto(pathToFileURL(path.join(root,"index.html")).href);
 const mobile=await page.evaluate(()=>({overflow:document.documentElement.scrollWidth>innerWidth}));
 const imageMeta=[];
 for(const item of manifest){
  const bytes=fs.readFileSync(path.join(root,item.local_path));
  const m=await sharp(bytes).metadata();
  const hash=crypto.createHash("sha256").update(bytes).digest("hex").toUpperCase();
  if(item.sha256&&item.sha256.toUpperCase()!==hash)errors.push("Hash mismatch "+item.id);
  item.bytes=bytes.length;item.sha256=hash;item.width=m.width;item.height=m.height;
  imageMeta.push({id:item.id,file:item.filename,width:m.width,height:m.height,format:m.format});
 }
 fs.writeFileSync(path.join(root,"image-sources.json"),JSON.stringify(manifest,null,2)+"\n","utf8");
 await browser.close();
 const lineCount=dialogue.reduce((n,s)=>n+s.lines.length,0);
 const japaneseCharacters=dialogue.flatMap(s=>s.lines).reduce((n,l)=>n+[...l.ja.replace(/\s/g,"")].length,0);
 const report={zh,ja,mobile,referenceOpened,lineCount,japaneseCharacters,uniqueImages:manifest.length,errors,imageMeta};
 fs.writeFileSync(path.join(root,"verification.json"),JSON.stringify(report,null,2)+"\n","utf8");
 console.log(JSON.stringify(report,null,2));
 if(errors.length||zh.sections!==12||zh.overflow||mobile.overflow||zh.unwantedName||zh.images.some(x=>!x.ok)||ja.lines!==lineCount||zh.lines!==lineCount||!ja.hiddenZh||!referenceOpened)process.exitCode=1;
})().catch(e=>{console.error(e);process.exitCode=1;});
