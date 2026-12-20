# -*- coding: utf-8 -*-
"""对照组实验：playwright CDP emulateNetworkConditions 限速是否真的可复现

组 A：CDP emulate upload=100KB/s → 上传 ok_ctrl1.mp4 (1.5MB) → 预期 ≥15s
组 B：不 emulate → 上传 ok_ctrl2.mp4 (3MB) → 预期 ~4s
两个组在同一脚本先后执行，文件均为噪点唯一化内容（避开秒传）。
"""
import os, json, time, traceback
from playwright.sync_api import sync_playwright

URL = ("https://qianchuan.jinritemai.com/tools/creative-management/video-library"
       "?aavid=1878397020984457&x_tt_random=1794387224240")
BASE = os.path.dirname(os.path.abspath(__file__))
USER_DATA = os.path.join(BASE, "browser_profile")

def log(m): print(m, flush=True)

NOISE = ("mon.", "mcs.", "abtest", "feelgood", "copilot", "mssdk", "imapi", "insight", "/list", "tnc3")

def run_upload(page, fname):
    cap = {"t0": None, "t1": None, "status": None}
    def on_req(r):
        if r.method == "POST" and (r.headers or {}).get("content-type", "").startswith("application/octet-stream") \
           and not any(n in r.url for n in NOISE):
            cap["t0"] = time.time()
            cap["url"] = r.url
    def on_resp(r):
        if r.request.method == "POST" and (r.request.headers or {}).get("content-type", "").startswith("application/octet-stream") \
           and not any(n in r.url for n in NOISE):
            cap["t1"] = time.time()
            cap["status"] = r.status
    page.on("request", on_req)
    page.on("response", on_resp)
    size = os.path.getsize(fname)
    page.locator("button:has-text('上传视频')").first.click(timeout=10000)
    time.sleep(3)
    with page.expect_file_chooser(timeout=20000) as fc:
        page.get_by_text("点击上传").first.click()
    fc.value.set_files([fname])
    log(f"  FILE_SET size={round(size/1024/1024,2)}MB")
    t0 = time.time()
    while time.time() - t0 < 240:
        time.sleep(3)
        done = page.evaluate("""() => {
          const els = Array.from(document.querySelectorAll('div,span'));
          for (const el of els) {
            const t = (el.textContent || '').trim();
            if (/^100%$/.test(t) && el.getBoundingClientRect().width > 0) return true;
          }
          return false;
        }""")
        if done or cap["t1"]:
            break
    # 等 upload response
    t1 = time.time()
    while time.time() - t1 < 60 and not cap["t1"]:
        time.sleep(1)
    page.on  # noop
    # 清掉千川抽屉（点确定，若可用），避免影响下一次
    page.evaluate("""() => {
      const btns = Array.from(document.querySelectorAll('button'))
        .filter(b => (b.textContent||'').replace(/\\s+/g,'') === '确定' && b.getBoundingClientRect().width > 0);
      const b = btns[btns.length-1];
      if (b && !b.disabled) b.click();
    }""")
    time.sleep(3)
    page.on  # noop
    dur = None
    if cap["t0"] and cap["t1"]:
        dur = cap["t1"] - cap["t0"]
    log(f"  UPLOAD_DURATION {None if dur is None else round(dur,1)}s status={cap['status']}")
    # 移除监听（playwright 无 remove_listener，重建 page 前不再复用）
    return dur, round(size/1024/1024, 2)

with sync_playwright() as p:
    ctx = p.chromium.launch_persistent_context(
        USER_DATA, headless=False, viewport={"width": 1500, "height": 950})
    try:
        # ---------- 组 A：限速 ----------
        pageA = ctx.new_page()
        pageA.goto(URL, wait_until="domcontentloaded", timeout=60000)
        pageA.locator("button:has-text('上传视频')").first.wait_for(state="visible", timeout=90000)
        cdp = ctx.new_cdp_session(pageA)
        cdp.send("Network.enable")
        cdp.send("Network.emulateNetworkConditions", {
            "offline": False, "latency": 0,
            "downloadThroughput": 50 * 1024 * 1024,
            "uploadThroughput": 100 * 1024,
        })
        log("GROUP A: CDP emulate 100KB/s")
        durA, mbA = run_upload(pageA, os.path.join(BASE, "ok_ctrl1.mp4"))

        # ---------- 组 B：不限速 ----------
        pageB = ctx.new_page()
        pageB.goto(URL, wait_until="domcontentloaded", timeout=60000)
        pageB.locator("button:has-text('上传视频')").first.wait_for(state="visible", timeout=90000)
        log("GROUP B: no emulation")
        durB, mbB = run_upload(pageB, os.path.join(BASE, "ok_ctrl2.mp4"))

        speedA = None if not durA else mbA * 1024 / durA   # KB/s
        speedB = None if not durB else mbB * 1024 / durB
        log(f"RESULT A: {round(speedA,0) if speedA else '?'} KB/s  B: {round(speedB,0) if speedB else '?'} KB/s")
        if speedA and speedB:
            verdict = "CDP LIMIT WORKS" if speedA < speedB * 0.5 else "CDP LIMIT NOT WORKING"
            log("VERDICT " + verdict)
    except Exception:
        log("ERR " + traceback.format_exc())
    time.sleep(5)
    ctx.close()
