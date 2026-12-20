# -*- coding: utf-8 -*-
"""快速诊断：加载页面，抓控制台错误 + 检查插件注入状态"""
import os, time, json
from playwright.sync_api import sync_playwright

URL = ("https://qianchuan.jinritemai.com/tools/creative-management/video-library"
       "?aavid=1878397020984457&x_tt_random=1794387224240")
BASE = os.path.dirname(os.path.abspath(__file__))
USER_DATA = os.path.join(BASE, "browser_profile")
EXT = os.path.join(os.path.dirname(BASE), "qianchuan-serial-upload")

def log(m): print(m, flush=True)

errs = []
msgs = []
with sync_playwright() as p:
    ctx = p.chromium.launch_persistent_context(
        USER_DATA, headless=False, viewport={"width": 1500, "height": 950},
        args=[f"--disable-extensions-except={EXT}", f"--load-extension={EXT}",
              "--disable-features=DisableLoadExtensionCommandLineSwitch"])
    page = ctx.pages[0] if ctx.pages else ctx.new_page()
    page.on("pageerror", lambda e: errs.append(str(e)[:300]))
    page.on("console", lambda m: msgs.append(f"[{m.type}] {m.text[:200]}") if m.type in ("error", "warning") else None)
    page.goto(URL, wait_until="domcontentloaded", timeout=60000)
    for i in range(12):
        time.sleep(5)
        try:
            st = page.evaluate("""() => ({
                panel: !!document.getElementById('qcsu-panel'),
                ball: !!document.getElementById('qcsu-ball'),
                dbg: typeof window.__qcsuDebug,
                btn: !!Array.from(document.querySelectorAll('button')).find(b => (b.textContent||'').includes('上传视频')),
                bodyLen: document.body ? document.body.innerText.length : -1,
            })""")
            log(f"T{(i+1)*5}s {json.dumps(st)}")
            if st["btn"]:
                break
        except Exception as e:
            log(f"T{(i+1)*5}s EVAL_ERR {str(e)[:120]}")
    log("PAGE_ERRORS " + json.dumps(errs, ensure_ascii=False))
    log("CONSOLE " + json.dumps(msgs[:20], ensure_ascii=False))
    page.screenshot(path=os.path.join(BASE, "shots", "diag_v91.png"))
    ctx.close()
