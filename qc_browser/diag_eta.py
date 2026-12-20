# -*- coding: utf-8 -*-
"""诊断：上传时打印测速数据源（字节样本 / 百分比样本 / 速度 / 剩余字节）"""
import os, json, time, traceback
from playwright.sync_api import sync_playwright

URL = ("https://qianchuan.jinritemai.com/tools/creative-management/video-library"
       "?aavid=1878397020984457&x_tt_random=1794387224240")
BASE = os.path.dirname(os.path.abspath(__file__))
USER_DATA = os.path.join(BASE, "browser_profile")
EXT = os.path.join(os.path.dirname(BASE), "qianchuan-serial-upload")
F = os.path.join(BASE, "ok_test3.mp4")

def log(m): print(m, flush=True)

CLEAN = """() => {
  localStorage.removeItem('qcsu_uploaded_v6');
  localStorage.removeItem('qcsu_stall_v6');
  return new Promise(res => {
    const rq = indexedDB.deleteDatabase('qcsu');
    rq.onsuccess = rq.onerror = rq.onblocked = () => res(1);
  });
}"""

with sync_playwright() as p:
    ctx = p.chromium.launch_persistent_context(
        USER_DATA, headless=False, viewport={"width": 1500, "height": 950},
        args=[f"--disable-extensions-except={EXT}", f"--load-extension={EXT}",
              "--disable-features=DisableLoadExtensionCommandLineSwitch"])
    page = ctx.pages[0] if ctx.pages else ctx.new_page()
    try:
        page.goto(URL, wait_until="domcontentloaded", timeout=60000)
        page.evaluate(CLEAN)
        page.reload(wait_until="domcontentloaded", timeout=60000)
        log("CLEANED")
        btn = page.locator("button:has-text('上传视频')").first
        btn.wait_for(state="visible", timeout=90000)
        btn.click(timeout=10000)
        time.sleep(3)
        log("DEBUG_HOOK=" + str(page.evaluate("() => typeof window.__qcsuDebug")))

        with page.expect_file_chooser(timeout=20000) as fc:
            page.get_by_text("点击上传").first.click()
        fc.value.set_files([F])
        t0 = time.time()
        for i in range(40):
            time.sleep(1)
            d = page.evaluate("() => (window.__qcsuDebug ? window.__qcsuDebug() : null)")
            el = round(time.time() - t0)
            log(f"T{el}s " + json.dumps(d, ensure_ascii=False))
            if d and d.get("eta") == "" and el > 5:
                break
    except Exception:
        log("ERR " + traceback.format_exc())
    time.sleep(6)
    ctx.close()
