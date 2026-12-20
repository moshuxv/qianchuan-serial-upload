# -*- coding: utf-8 -*-
"""观察成功路径：合规视频上传 -> 抓成功文案/确定按钮状态；并诊断抽屉所在 frame"""
import os, json, time, traceback
from playwright.sync_api import sync_playwright

URL = ("https://qianchuan.jinritemai.com/tools/creative-management/video-library"
       "?aavid=1878397020984457&x_tt_random=1794387224240")
BASE = os.path.dirname(os.path.abspath(__file__))
USER_DATA = os.path.join(BASE, "browser_profile")
VIDEO = os.path.join(BASE, "ok_test.mp4")

def log(m): print(m, flush=True)

def shot(page, name):
    try:
        page.screenshot(path=os.path.join(BASE, "shots", name))
        log(f"SHOT:{name}")
    except Exception:
        pass

SCAN = """() => ({
  drawer: !!document.querySelector('.oc-drawer'),
  inputs: document.querySelectorAll('input[type=file]').length,
  bodyHas: (document.body.innerText || '').includes('文件名称'),
  rows: Array.from(document.querySelectorAll('.oc-drawer tr, .oc-drawer [class*="table__row"], .oc-drawer [class*="table-row"]'))
    .map(r => (r.innerText || '').replace(/\\s+/g, ' ').trim().slice(0, 140))
    .filter(t => t && !t.startsWith('文件名称')),
  count: (document.querySelector('.oc-create-material-submit-bar-count') || {}).textContent || '',
  btns: Array.from(document.querySelectorAll('.oc-drawer button, .oc-create-material-submit-bar-btn-group button'))
    .map(b => ({t: (b.textContent || '').trim(), dis: !!b.disabled || String(b.className).includes('disabled')}))
    .filter(b => ['确定', '取消'].includes(b.t))
})"""

def scan_all(page):
    out = []
    for fr in page.frames:
        try:
            r = fr.evaluate(SCAN)
            if r["drawer"] or r["inputs"] or r["bodyHas"] or r["rows"]:
                r["url"] = fr.url[:80]
                out.append(r)
        except Exception:
            pass
    return out

with sync_playwright() as p:
    ctx = p.chromium.launch_persistent_context(
        USER_DATA, headless=False, viewport={"width": 1500, "height": 950})
    page = ctx.pages[0] if ctx.pages else ctx.new_page()
    try:
        page.goto(URL, wait_until="domcontentloaded", timeout=60000)
        btn = page.locator("button:has-text('上传视频')").first
        btn.wait_for(state="visible", timeout=90000)
        btn.click(timeout=10000)
        time.sleep(4)
        log("AFTER_OPEN=" + json.dumps(scan_all(page), ensure_ascii=False))

        with page.expect_file_chooser(timeout=15000) as fc:
            page.get_by_text("点击上传").first.click()
        fc.value.set_files(VIDEO)
        log("FILE_SET ok_test.mp4")

        seen = set()
        for i in range(45):
            time.sleep(2)
            info = scan_all(page)
            key = json.dumps(info, ensure_ascii=False)
            if key not in seen:
                seen.add(key)
                log(f"T{i*2}s " + json.dumps(info, ensure_ascii=False))
            flat = json.dumps(info, ensure_ascii=False)
            if "上传成功" in flat or ("不符合" in flat):
                log("TERMINAL")
                shot(page, "m_terminal.png")
                break

        shot(page, "m_final.png")
        log("OBSERVE_DONE")
    except Exception:
        log("ERR " + traceback.format_exc())
        shot(page, "m_error.png")
    time.sleep(30)
    ctx.close()
