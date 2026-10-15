"""Exercise the actual offline HTML in Chromium and record objective checks."""
import json
import argparse
import threading
from functools import partial
from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler
from urllib.parse import urlparse
from pathlib import Path
import numpy as np
from playwright.sync_api import sync_playwright

ap=argparse.ArgumentParser(); ap.add_argument('--package',type=Path,required=True); args=ap.parse_args()
root=args.package.resolve()
class QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self,*args): pass
server=ThreadingHTTPServer(('127.0.0.1',0),partial(QuietHandler,directory=str(root)))
threading.Thread(target=server.serve_forever,daemon=True).start()
errors=[]; requests=[]; checks={}
with sync_playwright() as p:
    browser=p.chromium.launch(executable_path='/usr/bin/chromium',headless=True,args=['--no-sandbox','--disable-dev-shm-usage'])
    page=browser.new_page(viewport={'width':1440,'height':1100},device_scale_factor=1)
    page.on('pageerror',lambda error:errors.append(str(error)))
    page.on('request',lambda req:requests.append(req.url))
    page.goto(f'http://127.0.0.1:{server.server_port}/index.html',wait_until='load',timeout=60000)
    page.locator('#hanzi').wait_for()
    assert page.locator('#error').is_hidden()
    assert page.locator('[data-word-index]').count()==10
    assert page.locator('[data-channel]').count()==64
    assert page.locator('#channel-count').inner_text()=='显示 64 / 64 通道'
    words=[]
    for i in range(10):
        page.locator(f'[data-word-index="{i}"]').click()
        words.append(page.locator('#hanzi').inner_text())
        assert page.locator('#asset-links a').count()==7
        for path in page.locator('#asset-links a').evaluate_all('(els)=>els.map(e=>e.getAttribute("href"))'):
            assert (root/path).is_file(),path
    assert ''.join(words)=='海山水火空雨花月雪石'
    checks['all_words_and_70_asset_links']=True
    page.locator('#clear-channels').click()
    assert page.locator('#channel-count').inner_text()=='显示 0 / 64 通道'
    assert page.locator('#empty').is_visible()
    page.locator('#all-channels').click()
    page.locator('#channel-search').fill('C3,C4')
    assert page.locator('#channel-count').inner_text()=='显示 4 / 64 通道'
    page.locator('#channel-search').fill('')
    page.locator('#amplitude').select_option('80')
    page.locator('#amplitude').select_option('20')
    page.locator('#time').evaluate('(e)=>{e.value=0;e.dispatchEvent(new Event("input"));}')
    t0=float(page.locator('#time').input_value())
    page.locator('#play').click(); page.wait_for_timeout(800); page.locator('#play').click()
    t1=float(page.locator('#time').input_value())
    assert t1>t0+.2,(t0,t1)
    checks['selection_shared_scale_and_playback']=True
    page.locator('[data-word-index="0"]').click()
    selected=['F3','F4','FC5','FC6','C3','C4','CP5','CP6']
    page.locator('details').evaluate('(e)=>e.open=true')
    for box in page.locator('[data-channel]').all():
        box.set_checked(box.get_attribute('data-channel') in selected)
    page.locator('details').evaluate('(e)=>e.open=false')
    assert page.locator('#channel-count').inner_text()=='显示 8 / 64 通道'
    page.screenshot(path=str(root/'figures/offline-viewer-preview.png'),full_page=True)
    v=page.evaluate('JSON.parse(document.getElementById("viewer-data").textContent).words[0].zh[4][100]')
    a=np.load(root/'data/synthetic_10words_64ch.npz')['data_uV']
    assert abs(v-float(a[0,0,0,4,100]))<=0.000501
    checks['embedded_signal_matches_npz_rounded_uV']=True
    page.locator('#all-channels').click()
    page.set_viewport_size({'width':390,'height':844})
    assert page.locator('#hanzi').is_visible()
    checks['mobile_layout_smoke']=True
    browser.close()
assert not errors,errors
server.shutdown()
assert all(urlparse(u).hostname=='127.0.0.1' for u in requests),requests
checks.update({'page_errors':errors,'external_network_requests':0,'tested_browser':'Chromium via Playwright; self-contained HTML served on localhost (managed browser blocks file URLs)','synthetic':True})
(root/'verification/viewer-audit.json').write_text(json.dumps(checks,ensure_ascii=False,indent=2)+'\n')
print(json.dumps(checks,ensure_ascii=False))
