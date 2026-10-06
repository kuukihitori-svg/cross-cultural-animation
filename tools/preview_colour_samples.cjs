// Exercise the local sample artifact in isolated headless Chrome; no user profile.
const { chromium } = require('C:/Users/24985/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/playwright');
const fs = require('fs');
const path = require('path');
const { pathToFileURL } = require('url');

function check(condition, message) {
  if (!condition) throw new Error(message);
}

async function waitFrame(page, id, frame) {
  await page.waitForFunction(({ id, frame }) => {
    const card = document.getElementById(id);
    return card?.dataset.loaded === 'true' && Number(card.dataset.currentFrame) === frame;
  }, { id, frame }, { timeout: 15000 });
}

async function decodeVideo(locator, time = 0.5) {
  return locator.evaluate((video, requestedTime) => new Promise(resolve => {
    let finished = false;
    const finish = result => {
      if (finished) return;
      finished = true;
      clearTimeout(timer);
      resolve(result);
    };
    const result = () => ({
      width: video.videoWidth,
      height: video.videoHeight,
      duration: video.duration,
      time: video.currentTime,
      decoded: video.readyState >= 2,
      paused: video.paused,
    });
    const timer = setTimeout(() => finish({ timeout: true, error: video.error?.message }), 20000);
    const seek = () => {
      const target = Math.min(requestedTime, Math.max(0.01, video.duration - 0.1));
      if (Math.abs(video.currentTime - target) < 0.001 && video.readyState >= 2) return finish(result());
      video.currentTime = target;
    };
    video.addEventListener('seeked', () => finish(result()), { once: true });
    video.addEventListener('error', () => finish({ error: video.error?.message || 'video error' }), { once: true });
    if (video.readyState >= 1) seek();
    else {
      video.addEventListener('loadedmetadata', seek, { once: true });
      video.load();
    }
  }), time);
}

async function main() {
  const sample = path.resolve(process.argv[2] || '丽兹素材库/校色样片/v1');
  const target = path.join(sample, '.cache', 'page_QA');
  fs.mkdirSync(target, { recursive: true });
  const browser = await chromium.launch({
    executablePath: 'C:/Program Files/Google/Chrome/Application/chrome.exe',
    headless: true,
  });
  const report = { status: 'running', sample, started_at: new Date().toISOString(), js_errors: [], console_errors: [], clips: [] };
  try {
    const context = await browser.newContext({ viewport: { width: 1440, height: 1100 } });
    const page = await context.newPage();
    page.on('pageerror', error => report.js_errors.push(error.message));
    page.on('console', message => { if (message.type() === 'error') report.console_errors.push(message.text()); });
    await page.goto(pathToFileURL(path.join(sample, 'index.html')).href, { waitUntil: 'load' });
    const data = JSON.parse(await page.locator('#sample-data').textContent());
    check(data.status === 'sample_pending_user_confirmation', 'Expected pending-confirmation samples');
    report.card_count = await page.locator('.clip').count();
    check(report.card_count === 3, `Expected 3 cards, found ${report.card_count}`);
    check(data.clips.map(c => c.id).join(',') === 'LZ001,LZ009,LZ014', 'Unexpected sample IDs');
    report.reference = await page.locator('#reference-image').evaluate(async im => {
      await im.decode();
      return { width: im.naturalWidth, height: im.naturalHeight, complete: im.complete };
    });
    check(report.reference.width > 0 && report.reference.height > 0, 'Reference image did not decode');

    // All 726 linked original/corrected PNGs are decoded by this browser.
    // Concurrency is bounded to four pairs to avoid holding the whole sequence in RAM.
    report.all_frame_images = await page.evaluate(async clips => {
      const encode = value => value.split('/').map(encodeURIComponent).join('/');
      const results = [];
      for (const clip of clips) {
        let decoded = 0;
        for (let start = 0; start < clip.frames.length; start += 4) {
          await Promise.all(clip.frames.slice(start, start + 4).map(async frame => {
            const filename = 'frame_' + String(frame.frame).padStart(6, '0') + '.png';
            for (const directory of [clip.original_rgba_directory, clip.rgba_directory]) {
              const im = new Image();
              im.src = encode(directory + '/' + filename);
              await im.decode();
              if (im.naturalWidth !== 1792 || im.naturalHeight !== 1216) {
                throw new Error(clip.id + ' #' + frame.frame + ' incorrect canvas: ' + im.naturalWidth + 'x' + im.naturalHeight);
              }
              decoded++;
            }
          }));
        }
        results.push({ id: clip.id, frame_pairs: clip.frames.length, decoded_images: decoded, canvas: [1792, 1216] });
      }
      return results;
    }, data.clips);

    for (const clip of data.clips) {
      const card = page.locator('#' + clip.id);
      await waitFrame(page, clip.id, 1);
      const slider = card.locator('.slider');
      await slider.evaluate(el => { el.value = 57; el.dispatchEvent(new Event('input', { bubbles: true })); });
      await waitFrame(page, clip.id, 57);
      check((await card.locator('.frame-readout').textContent()).includes('#057'), clip.id + ' frame readout did not follow slider');
      await card.locator('.prev').click();
      await waitFrame(page, clip.id, 56);
      check(await slider.inputValue() === '56', clip.id + ' previous frame failed');
      await card.locator('.next').click();
      await waitFrame(page, clip.id, 57);
      for (const region of ['canvas', 'hair', 'upper', 'skirt', 'boots']) {
        await card.locator('.region').selectOption(region);
        await waitFrame(page, clip.id, 57);
        check((await card.locator('.original-link').getAttribute('href')).endsWith('frame_000057.png'), clip.id + ' original frame changed during local zoom');
        check((await card.locator('.corrected-link').getAttribute('href')).endsWith('frame_000057.png'), clip.id + ' corrected frame changed during local zoom');
        const canvasSizes = await card.locator('.pair canvas').evaluateAll(canvases => canvases.map(c => [c.width, c.height]));
        check(JSON.stringify(canvasSizes) === '[[900,600],[900,600]]', clip.id + ' paired review viewport dimensions differ');
      }
      await card.locator('.pair').screenshot({ path: path.join(target, clip.id + '_boots.png') });
      await card.locator('canvas.corrected').click();
      check(await page.locator('#zoom-dialog').evaluate(el => el.open), clip.id + ' large view did not open');
      check((await page.locator('#zoom-title').textContent()).includes('第 57 帧'), clip.id + ' large view frame differs');
      await page.locator('#zoom-close').click();
      await card.locator('.region').selectOption('person');
      await waitFrame(page, clip.id, 57);
      const comparison = await decodeVideo(card.locator('video'));
      check(comparison.decoded && comparison.width > 0 && comparison.height > 0 && Math.abs(comparison.time - 0.5) < 0.02, clip.id + ' comparison video decode/seek failed: ' + JSON.stringify(comparison));
      let videoFrameReadout = null;
      if (data.version >= 4) {
        const readout = card.locator('.video-frame-readout');
        check(await readout.count() === 1, clip.id + ' missing video frame readout');
        check(await readout.getAttribute('aria-live') === 'off', clip.id + ' video frame readout must not announce every playback frame');
        await page.waitForFunction(id => {
          const el = document.querySelector('#' + id + ' .video-frame-readout');
          return el?.dataset.clipId === id && Number(el.dataset.videoFrame) === 13
            && Math.abs(Number(el.dataset.mediaTime) - 0.5) <= 0.0006;
        }, clip.id, { timeout: 10000 });
        check((await readout.textContent()).includes(clip.id) && (await readout.textContent()).includes('#013'), clip.id + ' seek 0.5 readout must show clip ID and frame 13');
        check(comparison.paused, clip.id + ' comparison seek should remain paused');
        const initial = await readout.evaluate(el => ({ ...el.dataset }));
        await card.locator('video').scrollIntoViewIfNeeded();
        await card.locator('video').evaluate(video => { video.muted = true; return video.play(); });
        await page.waitForFunction(({ id, callbacks }) => {
          const el = document.querySelector('#' + id + ' .video-frame-readout');
          if (!el || Number(el.dataset.videoFrame) <= 13) return false;
          return el.dataset.frameCallbackSupported !== 'true'
            || (Number(el.dataset.callbackCount) > callbacks && el.dataset.updateMethod === 'requestVideoFrameCallback');
        }, { id: clip.id, callbacks: Number(initial.callbackCount) }, { timeout: 10000 });
        const playing = await readout.evaluate(el => ({ ...el.dataset }));
        check(await slider.inputValue() === '57', clip.id + ' video playback unexpectedly moved the independent PNG slider');
        await waitFrame(page, clip.id, 57);
        await card.locator('video').evaluate(video => video.pause());
        const restored = await decodeVideo(card.locator('video'), 0.5);
        await page.waitForFunction(id => {
          const el = document.querySelector('#' + id + ' .video-frame-readout');
          return Number(el?.dataset.videoFrame) === 13 && Math.abs(Number(el.dataset.mediaTime) - 0.5) <= 0.0006;
        }, clip.id, { timeout: 10000 });
        check(restored.paused && Math.abs(restored.time - 0.5) <= 0.0006, clip.id + ' readout test did not restore paused video at 0.5');
        videoFrameReadout = { clip_id: clip.id, seek_frame: 13, seek_time: restored.time, paused: restored.paused,
          play_frame: Number(playing.videoFrame), play_media_time: Number(playing.mediaTime),
          update_method: playing.updateMethod, frame_callback_supported: playing.frameCallbackSupported === 'true',
          playback_updates: true, png_slider_independent: true };
      }
      const alpha = await page.evaluate(async value => {
        const video = document.createElement('video');
        video.preload = 'auto';
        video.muted = true;
        video.src = value.split('/').map(encodeURIComponent).join('/');
        video.setAttribute('data-alpha-test', 'true');
        video.style.display = 'none';
        document.body.append(video);
        return true;
      }, clip.alpha_video);
      check(alpha, 'Could not create alpha-video review element');
      const alphaState = await decodeVideo(page.locator('video[data-alpha-test]'));
      check(alphaState.decoded && alphaState.width === 1792 && alphaState.height === 1216 && Math.abs(alphaState.time - 0.5) < 0.02, clip.id + ' alpha WebM decode/seek failed: ' + JSON.stringify(alphaState));
      await page.locator('video[data-alpha-test]').evaluate(v => { v.pause(); v.removeAttribute('src'); v.load(); v.remove(); });
      check(await card.locator('.sheets a').count() === 11, clip.id + ' contact-sheet links incomplete');
      await card.locator('.sheets a').evaluateAll(async links => {
        for (const link of links) {
          const im = new Image();
          im.src = link.href;
          await im.decode();
          if (im.naturalWidth !== 1400 || im.naturalHeight !== 1742) throw new Error('Incorrect full contact sheet: ' + link.href);
        }
      });
      let waistPages = 0;
      if (data.version >= 2) {
        await card.locator('.waist-sheets summary').click();
        check(await card.locator('.waist-sheets').evaluate(el => el.open), clip.id + ' waist review did not expand');
        waistPages = await card.locator('.waist-sheets a').count();
        check(waistPages === 11, clip.id + ' waist contact-sheet links incomplete');
        await card.locator('.waist-sheets a').evaluateAll(async links => {
          for (const link of links) {
            const im = new Image();
            im.src = link.href;
            await im.decode();
            if (im.naturalWidth !== 1400 || im.naturalHeight !== 942) throw new Error('Incorrect waist review image: ' + link.href);
          }
        });
        await card.locator('.waist-sheets summary').click();
      }
      let boundaryPages = 0;
      if (data.version >= 4) {
        for (const region of ['upper', 'lower']) {
          const sheets = card.locator('.boundary-sheets[data-boundary-region="' + region + '"]');
          check(await sheets.count() === 1, clip.id + ' missing high-resolution ' + region + ' boundary review');
          await sheets.locator('summary').click();
          check(await sheets.evaluate(el => el.open), clip.id + ' high-resolution boundary review did not expand');
          const count = await sheets.locator('a').count();
          check(count === 11, clip.id + ' incomplete high-resolution ' + region + ' review links');
          await sheets.locator('a').evaluateAll(async links => {
            for (const link of links) {
              const im = new Image();
              im.src = link.href;
              await im.decode();
              if (im.naturalWidth < 1440 || im.naturalHeight < 600) throw new Error('High-resolution boundary image too small: ' + link.href);
            }
          });
          boundaryPages += count;
          await sheets.locator('summary').click();
        }
      }
      report.clips.push({ id: clip.id, frame_controls: true, paired_local_zoom: true, large_view: true, contact_sheet_pages: 11, waist_contact_sheet_pages: waistPages, high_resolution_boundary_pages: boundaryPages, comparison_video: comparison, video_frame_readout: videoFrameReadout, alpha_video: alphaState });
    }
    await page.locator('#LZ001 .controls').scrollIntoViewIfNeeded();
    await page.screenshot({ path: path.join(target, 'desktop_inspector.png') });
    await page.evaluate(() => window.scrollTo(0, 0));
    await page.screenshot({ path: path.join(target, 'desktop.png') });
    await page.setViewportSize({ width: 390, height: 844 });
    await page.screenshot({ path: path.join(target, 'mobile.png') });
    report.mobile_overflow_px = await page.evaluate(() => document.documentElement.scrollWidth - innerWidth);
    check(report.mobile_overflow_px <= 1, 'Mobile horizontal overflow: ' + report.mobile_overflow_px);
    await page.locator('#LZ001 .controls').scrollIntoViewIfNeeded();
    await page.screenshot({ path: path.join(target, 'mobile_inspector.png') });
    check(report.js_errors.length === 0, 'Page JavaScript errors: ' + report.js_errors.join('; '));
    check(report.console_errors.length === 0, 'Browser console errors: ' + report.console_errors.join('; '));
    report.status = 'pass';
    report.completed_at = new Date().toISOString();
    fs.writeFileSync(path.join(target, 'report.json'), JSON.stringify(report, null, 2) + '\n');
    console.log(JSON.stringify(report));
  } catch (error) {
    report.status = 'fail';
    report.failure = error.message;
    report.completed_at = new Date().toISOString();
    fs.writeFileSync(path.join(target, 'report.json'), JSON.stringify(report, null, 2) + '\n');
    throw error;
  } finally {
    await browser.close();
  }
}

main().catch(error => { console.error(error.stack); process.exitCode = 1; });
