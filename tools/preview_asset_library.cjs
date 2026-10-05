// Local artifact QA in an isolated headless browser. No user browser profile.
const { chromium } = require('C:/Users/24985/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/playwright');
const fs = require('fs');
const path = require('path');
const { pathToFileURL } = require('url');
async function main() {
  const root = path.resolve(process.argv[2] || '丽兹素材库');
  const target = path.join(root, '.cache', 'page_qa');
  fs.mkdirSync(target, { recursive: true });
  const browser = await chromium.launch({ executablePath: 'C:/Program Files/Google/Chrome/Application/chrome.exe', headless: true });
  try {
    const page = await browser.newPage({ viewport: { width: 1440, height: 1100 } });
    const jsErrors = [];
    page.on('pageerror', error => jsErrors.push(error.message));
    await page.goto(pathToFileURL(path.join(root, 'index.html')).href, { waitUntil: 'load' });
    await page.locator('#LZ001').waitFor();
    const count = await page.locator('.card').count();
    if (count !== 44) throw new Error('Expected 44 cards; found ' + count);
    await page.locator('#search').fill('托帽右移');
    const visibleSearch = await page.locator('.card:visible').count();
    if (visibleSearch !== 1 || !(await page.locator('#LZ032').isVisible())) throw new Error('Name search failed');
    await page.locator('#reset').click();
    const raw = await page.locator('#asset-data').textContent();
    const data = JSON.parse(raw);
    const expectedReuse = data.assets.filter(a => a.reusable_rating === '推荐').length;
    await page.locator('#reuse').selectOption({ label: '推荐' });
    if (await page.locator('.card:visible').count() !== expectedReuse) throw new Error('Reuse filter failed');
    await page.locator('#reset').click();
    await page.locator('#appearance').selectOption({ label: '蓝灰发蓝金裙' });
    const expectedAppearance = data.assets.filter(a => a.appearance_group === '蓝灰发蓝金裙').length;
    if (await page.locator('.card:visible').count() !== expectedAppearance) throw new Error('Appearance filter failed');
    await page.locator('#reset').click();
    const first = page.locator('#LZ001');
    await first.locator('summary', { hasText: '逐帧查看' }).click();
    const slider = first.locator('[data-role=frameRange]');
    await slider.evaluate(el => { el.value = 60; el.dispatchEvent(new Event('input', { bubbles: true })); });
    if (!(await first.locator('.frame-label').textContent()).includes('#000060')) throw new Error('Frame slider failed');
    const expectedCanvas = data.assets[0].transform.canvas_size;
    await first.locator('.inspector img').evaluate(async (im, size) => { await im.decode(); if(im.naturalWidth!==size[0] || im.naturalHeight!==size[1]) throw new Error('Transparent frame canvas mismatch'); }, expectedCanvas);
    await first.locator('[data-role=prev]').click();
    if (await slider.inputValue() !== '59') throw new Error('Previous-frame control failed');
    await first.locator('[data-role=next]').click();
    await first.locator('[data-role=frameMode]').selectOption('source');
    await first.locator('.inspector img').evaluate(async im => { await im.decode(); if(im.naturalWidth!==1112) throw new Error('Source frame incorrect'); });
    await first.locator('[data-role=frameMode]').selectOption('transparent');
    await first.locator('summary', { hasText: '逐帧查看' }).click();
    await first.locator('[data-role=videoMode]').selectOption({label:'原始视频'});
    const videoState = await first.locator('video').evaluate(video => new Promise(resolve => {
      if (video.readyState >= 1) return resolve({duration:video.duration,width:video.videoWidth,height:video.videoHeight});
      const timer=setTimeout(()=>resolve({timeout:true,error:video.error?.message}),10000);
      video.addEventListener('loadedmetadata',()=>{clearTimeout(timer);resolve({duration:video.duration,width:video.videoWidth,height:video.videoHeight});},{once:true});
      video.addEventListener('error',()=>{clearTimeout(timer);resolve({error:video.error?.message});},{once:true});
      video.load();
    }));
    if (videoState.error || videoState.timeout || !videoState.width) throw new Error('Source video did not load');
    await first.locator('[data-role=videoMode]').selectOption({label:'透明 WebM'});
    const alphaVideoState = await first.locator('video').evaluate(video => new Promise(resolve => {
      const timer=setTimeout(()=>resolve({timeout:true,error:video.error?.message}),15000);
      const seek=()=>{video.currentTime=.5;};
      video.addEventListener('seeked',()=>{clearTimeout(timer);resolve({width:video.videoWidth,height:video.videoHeight,time:video.currentTime,decoded:video.readyState>=2});},{once:true});
      video.addEventListener('error',()=>{clearTimeout(timer);resolve({error:video.error?.message});},{once:true});
      if(video.readyState>=1) seek(); else video.addEventListener('loadedmetadata',seek,{once:true});
    }));
    if (!alphaVideoState.decoded || alphaVideoState.width!==expectedCanvas[0] || alphaVideoState.height!==expectedCanvas[1]) throw new Error('Alpha WebM could not be decoded by browser: '+JSON.stringify(alphaVideoState));
    await page.evaluate(() => window.scrollTo(0,0));
    await page.screenshot({ path: path.join(target,'desktop.png') });
    await page.setViewportSize({ width:390,height:844 });
    await page.screenshot({ path:path.join(target,'mobile.png') });
    const overflow = await page.evaluate(()=>document.documentElement.scrollWidth-innerWidth);
    if (overflow>2) throw new Error('Mobile horizontal overflow: '+overflow);
    if (jsErrors.length) throw new Error('Page JavaScript errors: '+jsErrors.join('; '));
    const report={mode:data.mode,cards:count,search:true,reuse_filter:true,appearance_filter:true,frame_controls:true,source_and_alpha_images:true,videoState,alphaVideoState,mobile_overflow_px:overflow,jsErrors};
    fs.writeFileSync(path.join(target,'report.json'),JSON.stringify(report,null,2));
    console.log(JSON.stringify(report));
  } finally { await browser.close(); }
}
main().catch(error=>{console.error(error.stack);process.exitCode=1;});
