// Exercise the offline library as the user sees it; report exact test scope.
const fs=require('fs');const path=require('path');const {pathToFileURL}=require('url');
const {chromium}=require('C:/Users/24985/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/playwright');
const root=path.resolve('丽兹素材库/统一校色/v1'),out=path.join(root,'审阅/浏览界面');fs.mkdirSync(out,{recursive:true});
const assert=(ok,message)=>{if(!ok)throw new Error(message)};
(async()=>{
 const browser=await chromium.launch({channel:'chrome',headless:true});const page=await browser.newPage({viewport:{width:1440,height:1100}});const errors=[];
 page.on('pageerror',e=>errors.push(e.message));await page.goto(pathToFileURL(path.join(root,'index.html')).href);
 await page.waitForFunction(()=>document.getElementById('loading').textContent.startsWith('同号 PNG 已载入'));
 const data=await page.evaluate(()=>JSON.parse(document.getElementById('library-data').textContent));const probes=[];
 for(const c of data.clips){
  await page.locator('#chooser').selectOption(c.id);await page.waitForFunction(id=>document.getElementById('png-readout').textContent.includes(id)&&document.getElementById('loading').textContent.startsWith('同号 PNG 已载入'),c.id);
  for(const n of [1,Math.round(c.frame_count/2),c.frame_count]){
   await page.locator('#slider').evaluate((el,n)=>{el.value=n;el.dispatchEvent(new Event('input',{bubbles:true}))},n);
   await page.waitForFunction(n=>document.getElementById('png-readout').textContent.includes('#'+String(n).padStart(3,'0'))&&document.getElementById('loading').textContent.startsWith('同号 PNG 已载入'),n);
   assert(await page.locator('#corrected-link').getAttribute('href')!==await page.locator('#original-link').getAttribute('href'),'original and revised PNG links coincide');
  }
  const wanted=c.frames[Math.min(c.frame_count-1,Math.floor(c.frame_count/3))];
  await page.locator('#video').evaluate((v,t)=>{v.currentTime=t},wanted.time_sec+.002);
  await page.waitForFunction(n=>document.getElementById('video-readout').textContent.includes('#'+String(n).padStart(3,'0')),wanted.frame);
  await page.locator('#from-video').click();await page.waitForFunction(n=>document.getElementById('png-readout').textContent.includes('#'+String(n).padStart(3,'0'))&&document.getElementById('loading').textContent.startsWith('同号 PNG 已载入'),wanted.frame);
  await page.locator('#crop').selectOption('lower');await page.locator('#corrected').click();assert(await page.locator('#zoom').evaluate(e=>e.open),'zoom dialog failed');await page.locator('#close').click();
  assert(await page.locator('#reviews a').count()===c.review_pages.length,'review links incomplete');
  probes.push({id:c.id,frame_count:c.frame_count,png_frame_probes:[1,Math.round(c.frame_count/2),c.frame_count],video_readout_frame:wanted.frame,zoom:true,review_link_count:c.review_pages.length});
 }
 if(data.clips.length){await page.locator('#search').fill(data.clips[0].id);assert(await page.locator('#chooser option').count()===1,'ID filter failed');await page.locator('#search').fill('没有这个素材XYZ');assert(await page.locator('#empty').isVisible(),'empty state failed');await page.locator('#search').fill('');await page.locator('#chooser').selectOption(data.clips[0].id);}
 await page.screenshot({path:path.join(out,'desktop.png'),fullPage:true});await page.setViewportSize({width:390,height:844});
 assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),'mobile page overflows');await page.screenshot({path:path.join(out,'mobile.png'),fullPage:true});
 assert(!errors.length,'Browser script errors: '+errors.join('; '));
 const report={status:'passed',generated_at:new Date().toISOString(),library_status:data.status,clip_count:data.clips.length,test_scope:'Every exported clip: first/middle/final PNG pair; source-timed video seek/readout and PNG locator; lower zoom; review-link counts; ID/empty filters; desktop/mobile screenshots. Pixel audit separately covers all PNG files.',probes,browser_errors:errors,mobile_overflow:false};
 fs.writeFileSync(path.join(root,'审阅/浏览功能核验.json'),JSON.stringify(report,null,2)+'\n');await browser.close();console.log(JSON.stringify({status:report.status,clips:probes.length}));
})().catch(e=>{console.error(e);process.exitCode=1});
