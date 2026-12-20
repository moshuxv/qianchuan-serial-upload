# -*- coding: utf-8 -*-
"""隔离实验 v2：放宽捕获，记录所有 POST 请求，判断限速到底有没有生效"""
import os, time, traceback
from playwright.sync_api import sync_playwright

URL = ("https://qianchuan.jinritemai.com/tools/creative-management/video-library"
       "?aavid=1878397020984457&x_tt_random=1794387224240")
BASE = os.path.dirname(os.path.abspath(__file__))
USER_DATA = os.path.join(BASE, "browser_profile")
F = os.path.join(BASE, "ok_test3.mp4")
LIMIT = 100 * 1024  # 100 KB/s

def log(m): print(m, flush=True)

NOISE = ("mon.", "mcs.", "abtest", "feelgood", "copilot", "mssdk", "imapi", "insight", "tnc3", "/list")

with sync_playwright() as p:
    ctx = p.chromium.launch_persistent_context(
        USER_DATA, headless=False, viewport={"width": 1500, "height": 950})
    page = ctx.pages[0] if ctx.pages else ctx.new_page()
    reqs = []
    page.on("request", lambda r: reqs.append({
        "t": time.time(), "url": r.url, "m": r.method, "rt": r.resource_type,
        "ct": (r.headers or {}).get("content-type", "")}) if r.method in ("POST", "PUT") else None)
    try:
        page.goto(URL, wait_until="domcontentloaded", timeout=60000)
        cdp = ctx.new_cdp_session(page)
        cdp.send("Network.enable")
        cdp.send("Network.emulateNetworkConditions", {
            "offline": False, "latency": 0,
            "downloadThroughput": 50 * 1024 * 1024,
            "uploadThroughput": LIMIT,
        })
        log("CDP throttle applied (page session)")

        btn = page.locator("button:has-text('上传视频')").first
        btn.wait_for(state="visible", timeout=90000)
        btn.click(timeout=10000)
        time.sleep(3)
        reqs.clear()
        with page.expect_file_chooser(timeout=20000) as fc:
            page.get_by_text("点击上传").first.click()
        fc.value.set_files([F])
        log(f"FILE_SET size={os.path.getsize(F)}")
        # 观察进度条文本 120 秒
        t0 = time.time()
        seen = set()
        while time.time() - t0 < 150:
            time.sleep(5)
            txt = page.evaluate("""() => {
              const els = Array.from(document.querySelectorAll('div,span'));
              const hits = [];
              for (const el of els) {
                const t = (el.textContent || '').trim();
                if (/\\d+%/.test(t) && t.length < 30 && el.getBoundingClientRect().width > 0) hits.push(t);
              }
              return hits.slice(0, 8).join(' | ');
            }""")
            if txt and txt not in seen:
                seen.add(txt)
                log(f"T{int(time.time()-t0)}s PROG: {txt}")
        log("--- POST requests (non-noise) ---")
        base_t = reqs[0]["t"] if reqs else 0
        for r in reqs:
            u = r["url"]
            if any(n in u for n in NOISE):
                continue
            log(f"+{round(r['t']-base_t,1)}s {r['m']} {r['rt']} ct={r['ct'][:40]} {u.split('?')[0][:150]}")
        log(f"TOTAL_POST={len(reqs)}")
    except Exception:
        log("ERR " + traceback.format_exc())
    time.sleep(5)
    ctx.close()
