# -*- coding: utf-8 -*-
"""隔离实验：CDP Network.emulateNetworkConditions 是否能限到 Worker 里的上传请求

不加载扩展，直接用 playwright CDP session 下发限速，传 3.3MB 视频测 tos 耗时。
- 若耗时 >= 25s：page session 有效 → 插件链路问题
- 若仍 ~3s：worker 请求不受 page session 影响 → 需 auto-attach worker targets（实验2）
"""
import os, time, traceback
from playwright.sync_api import sync_playwright

URL = ("https://qianchuan.jinritemai.com/tools/creative-management/video-library"
       "?aavid=1878397020984457&x_tt_random=1794387224240")
BASE = os.path.dirname(os.path.abspath(__file__))
USER_DATA = os.path.join(BASE, "browser_profile")
F = os.path.join(BASE, "ok_test3.mp4")
LIMIT = 100 * 1024  # 100 KB/s

def log(m): print(m, flush=True)

with sync_playwright() as p:
    ctx = p.chromium.launch_persistent_context(
        USER_DATA, headless=False, viewport={"width": 1500, "height": 950})
    page = ctx.pages[0] if ctx.pages else ctx.new_page()
    tos = {"t0": None, "t1": None, "status": None}
    page.on("request", lambda r: tos.update({"t0": time.time(), "url": r.url})
            if "tos-" in r.url and "/upload/" in r.url else None)
    page.on("response", lambda r: tos.update({"t1": time.time(), "status": r.status})
            if "tos-" in r.url and "/upload/" in r.url else None)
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
        with page.expect_file_chooser(timeout=20000) as fc:
            page.get_by_text("点击上传").first.click()
        fc.value.set_files([F])
        log(f"FILE_SET size={os.path.getsize(F)}")
        # 等上传请求结束
        t0 = time.time()
        while time.time() - t0 < 300:
            time.sleep(2)
            if tos.get("t1"):
                break
        if tos.get("t1"):
            dur = tos["t1"] - tos["t0"]
            log(f"TOS_DURATION {round(dur,1)}s status={tos['status']} -> {'LIMITED' if dur >= 25 else 'NOT LIMITED'}")
        else:
            log("NO TOS REQUEST CAPTURED")
    except Exception:
        log("ERR " + traceback.format_exc())
    time.sleep(5)
    ctx.close()
