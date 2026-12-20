# -*- coding: utf-8 -*-
"""诊断 v2：网络层捕获上传请求（含 WebWorker 发出的），确认分片结构"""
import os, json, time, traceback
from playwright.sync_api import sync_playwright

URL = ("https://qianchuan.jinritemai.com/tools/creative-management/video-library"
       "?aavid=1878397020984457&x_tt_random=1794387224240")
BASE = os.path.dirname(os.path.abspath(__file__))
USER_DATA = os.path.join(BASE, "browser_profile")
EXT = os.path.join(os.path.dirname(BASE), "qianchuan-serial-upload")
F = os.path.join(BASE, "ok_test3.mp4")   # 3.3MB，能看出分片
F_SIZE = os.path.getsize(F)

def log(m): print(m, flush=True)

def is_upload_req(r):
    try:
        if r.method not in ("POST", "PUT"):
            return False
        u = r.url
        if any(s in u for s in ("mon.", "mcs.", "abtest", "feelgood", "copilot", "mssdk", "imapi", "insight")):
            return False
        rt = r.resource_type
        if rt not in ("xhr", "fetch"):
            return False
        # 内容长度或 URL 特征
        return True
    except Exception:
        return False

with sync_playwright() as p:
    ctx = p.chromium.launch_persistent_context(
        USER_DATA, headless=False, viewport={"width": 1500, "height": 950},
        args=[f"--disable-extensions-except={EXT}", f"--load-extension={EXT}",
              "--disable-features=DisableLoadExtensionCommandLineSwitch"])
    page = ctx.pages[0] if ctx.pages else ctx.new_page()
    reqs = []
    page.on("request", lambda r: reqs.append({
        "t": time.time(),
        "url": r.url,
        "method": r.method,
        "rt": r.resource_type,
        "ct": (r.headers or {}).get("content-type", ""),
        "cl": (r.headers or {}).get("content-length", ""),
        "range": (r.headers or {}).get("content-range", ""),
        "frame": r.frame.url[:60],
    }) if is_upload_req(r) else None)
    done_resps = []
    page.on("response", lambda r: done_resps.append({
        "t": time.time(), "url": r.url.split("?")[0], "status": r.status
    }) if is_upload_req(r.request) else None)
    try:
        page.goto(URL, wait_until="domcontentloaded", timeout=60000)
        btn = page.locator("button:has-text('上传视频')").first
        btn.wait_for(state="visible", timeout=90000)
        btn.click(timeout=10000)
        time.sleep(3)
        reqs.clear(); done_resps.clear()
        with page.expect_file_chooser(timeout=20000) as fc:
            page.get_by_text("点击上传").first.click()
        fc.value.set_files([F])
        log(f"FILE_SET size={F_SIZE} waiting ...")
        t0 = time.time()
        while time.time() - t0 < 180:
            time.sleep(3)
            try:
                lg = page.evaluate("()=>{const e=document.getElementById('qcsu-log');return e?e.textContent:''}")
                if "完成：ok_test3" in lg or "队列处理完毕" in lg:
                    log(f"DONE_AT {round(time.time()-t0)}s")
                    break
            except Exception:
                pass
        time.sleep(3)
        log(f"CAPTURED {len(reqs)} requests")
        for r in reqs:
            u = r["url"]
            short = u.split("?")[0]
            log(f"REQ t=+{round(r['t']-reqs[0]['t'],2)}s {r['method']} {r['rt']} ct={r['ct'][:40]} cl={r['cl']} cr={r['range']}\n    {short[:160]}")
        log("--- responses ---")
        for r in done_resps[:40]:
            log(f"RESP +{round(r['t']-reqs[0]['t'],2)}s {r['status']} {r['url'][:120]}")
    except Exception:
        log("ERR " + traceback.format_exc())
    time.sleep(6)
    ctx.close()
