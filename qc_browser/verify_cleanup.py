# -*- coding: utf-8 -*-
"""验证测试视频是否已删除"""
import os, json, time
from playwright.sync_api import sync_playwright

URL = ("https://qianchuan.jinritemai.com/tools/creative-management/video-library"
       "?aavid=1878397020984457&x_tt_random=1794387224240")
BASE = os.path.dirname(os.path.abspath(__file__))
USER_DATA = os.path.join(BASE, "browser_profile")

with sync_playwright() as p:
    ctx = p.chromium.launch_persistent_context(USER_DATA, headless=False,
                                              viewport={"width": 1500, "height": 950})
    page = ctx.pages[0] if ctx.pages else ctx.new_page()
    page.goto(URL, wait_until="commit", timeout=120000)
    page.locator("button:has-text('上传视频')").first.wait_for(state="visible", timeout=90000)
    time.sleep(8)
    res = page.evaluate("""() => {
      const rows = Array.from(document.querySelectorAll('tr')).map(r => (r.innerText||'').replace(/\\s+/g,' ').slice(0,60));
      return {
        total: rows.length,
        testRows: rows.filter(t => /ok_test/.test(t)),
        sample: rows.slice(0, 6)
      };
    }""")
    print("VERIFY=" + json.dumps(res, ensure_ascii=False, indent=1), flush=True)
    page.screenshot(path=os.path.join(BASE, "shots", "r_verify.png"))
    print("SHOT:r_verify.png", flush=True)
    time.sleep(3)
    ctx.close()
