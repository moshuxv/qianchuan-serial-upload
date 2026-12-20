# -*- coding: utf-8 -*-
"""探索9：下载页面JS bundle，定位'不符合规范'校验逻辑"""
import os, json, time, traceback, re
import requests
from playwright.sync_api import sync_playwright

URL = ("https://qianchuan.jinritemai.com/tools/creative-management/video-library"
       "?aavid=1878397020984457&x_tt_random=1794387224240")
BASE = os.path.dirname(os.path.abspath(__file__))

KEYWORDS = ["不符合规范", "上传成功", "重新上传"]

def log(m): print(m, flush=True)

with sync_playwright() as p:
    ctx = p.chromium.launch_persistent_context(
        USER_DATA := os.path.join(BASE, "browser_profile"), headless=False,
        viewport={"width": 1500, "height": 950},
        args=["--disable-blink-features=AutomationControlled"])
    page = ctx.pages[0] if ctx.pages else ctx.new_page()
    try:
        page.goto(URL, wait_until="domcontentloaded", timeout=60000)
        page.locator("button:has-text('上传视频')").first.wait_for(state="visible", timeout=90000)
        # 触发抽屉加载更多 chunk
        page.locator("button:has-text('上传视频')").first.click()
        time.sleep(6)

        srcs = set()
        for fr in page.frames:
            try:
                urls = fr.evaluate("""() => {
                  const s = new Set();
                  for (const el of document.querySelectorAll('script[src]')) s.add(el.src);
                  return Array.from(s);
                }""")
                srcs.update(urls)
            except Exception:
                pass
        log(f"SCRIPTS={len(srcs)}")

        sess = requests.Session()
        sess.headers.update({"User-Agent": "Mozilla/5.0", "Referer": "https://qianchuan.jinritemai.com/"})
        hits = 0
        for u in sorted(srcs):
            try:
                r = sess.get(u, timeout=20)
                if r.status_code != 200:
                    continue
                txt = r.text
                for kw in KEYWORDS:
                    for m in re.finditer(re.escape(kw), txt):
                        s = max(0, m.start() - 1200)
                        e = min(len(txt), m.end() + 1200)
                        hits += 1
                        log(f"===== HIT[{kw}] in {u[-80]} pos={m.start()} =====")
                        log(txt[s:e].replace("\n", " "))
                        if hits > 12:
                            break
                    if hits > 12:
                        break
            except Exception:
                continue
            if hits > 12:
                break
        log(f"DONE hits={hits}")
    except Exception:
        log("ERR " + traceback.format_exc())
    ctx.close()
