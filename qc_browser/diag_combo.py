# -*- coding: utf-8 -*-
"""组合实验 4：独立 chrome（--remote-debugging-port）+ playwright connect_over_cdp 只做观察/操作

- 限速由扩展 chrome.debugger 下发（cfg 已持久化 speedLimitKBs=100，页面加载即自动 attach）
- playwright 只：看页面状态、点上传按钮、传文件、记录 tos 请求耗时；不下发任何 emulation
- 若 tos 耗时 ~45s → chrome.debugger 生效；~3s → 不生效（多 client 场景）
同时弄清 diag_real2/3 中"按钮迟迟不出现"的页面真实状态。
"""
import os, json, time, subprocess, traceback
from playwright.sync_api import sync_playwright

URL = ("https://qianchuan.jinritemai.com/tools/creative-management/video-library"
       "?aavid=1878397020984457&x_tt_random=1794387224240")
BASE = os.path.dirname(os.path.abspath(__file__))
USER_DATA = os.path.join(BASE, "browser_profile")
EXT = os.path.join(os.path.dirname(BASE), "qianchuan-serial-upload")
F = os.path.join(BASE, "ok_test3.mp4")
CHROME = r"C:\Users\Administrator\AppData\Local\ms-playwright\chromium-1234\chrome-win64\chrome.exe"

def log(m): print(m, flush=True)

proc = subprocess.Popen(
    [CHROME, f"--user-data-dir={USER_DATA}", f"--load-extension={EXT}",
     "--disable-features=DisableLoadExtensionCommandLineSwitch",
     "--no-first-run", "--no-default-browser-check",
     "--remote-debugging-port=9223", URL],
    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
log(f"chrome started pid={proc.pid}")

tos = {"t0": None, "t1": None, "status": None}
try:
    with sync_playwright() as pw:
        time.sleep(6)
        browser = pw.chromium.connect_over_cdp("http://127.0.0.1:9223")
        page = None
        for ctx in browser.contexts:
            for pg in ctx.pages:
                if "qianchuan" in pg.url or "jinritemai" in pg.url:
                    page = pg
        if not page:
            page = browser.contexts[0].pages[0]
        log(f"PAGE_URL {page.url[:120]}")
        btn = page.locator("button:has-text('上传视频')").first
        try:
            btn.wait_for(state="visible", timeout=120000)
            log("BTN_VISIBLE")
        except Exception:
            log(f"BTN_TIMEOUT url={page.url[:120]}")
            log("TITLE " + (page.title() or "")[:80])
            raise SystemExit
        r0 = page.evaluate("()=>window.__qcsuSpeedResult")
        log("SPEED_RESULT " + json.dumps(r0, ensure_ascii=False))
        time.sleep(2)
        # 重放一次限速（确保 chrome.debugger 是最后下发的 session）
        page.evaluate("()=>window.postMessage({source:'qcsu-main',type:'speed',kbs:100},'*')")
        time.sleep(3)
        r1 = page.evaluate("()=>window.__qcsuSpeedResult")
        log("SPEED_RESULT2 " + json.dumps(r1, ensure_ascii=False))

        page.on("request", lambda r: tos.update({"t0": time.time()})
                if ("/upload/" in r.url and ("tos-" in r.url or "bytedancevod" in r.url or "snssdk" in r.url)) else None)
        page.on("response", lambda r: tos.update({"t1": time.time(), "status": r.status})
                if ("/upload/" in r.url and ("tos-" in r.url or "bytedancevod" in r.url or "snssdk" in r.url)) else None)

        btn.click(timeout=10000)
        time.sleep(3)
        with page.expect_file_chooser(timeout=20000) as fc:
            page.get_by_text("点击上传").first.click()
        fc.value.set_files([F])
        log(f"FILE_SET size={os.path.getsize(F)}")
        t0 = time.time()
        last = ""
        while time.time() - t0 < 300:
            time.sleep(5)
            try:
                st = page.evaluate("""() => {
                  const g = (id) => { const e = document.getElementById(id); return e ? e.textContent : null; };
                  return { state: g('qcsu-state'), q: g('qcsu-queue'),
                           log: (g('qcsu-log') || '').slice(-200) };
                }""")
            except Exception:
                continue
            line = json.dumps(st, ensure_ascii=False)
            if line != last:
                last = line
                log(f"T{int(time.time()-t0)}s {line}")
            if "队列处理完毕" in (st.get("log") or ""):
                break
        if tos.get("t1") and tos.get("t0"):
            dur = tos["t1"] - tos["t0"]
            log(f"TOS_DURATION {round(dur,1)}s -> {'LIMITED' if dur >= 25 else 'NOT LIMITED'}")
        else:
            log(f"NO_TOS req={tos.get('t0') is not None} resp={tos.get('t1') is not None}")
except SystemExit:
    pass
except Exception:
    log("ERR " + traceback.format_exc())
finally:
    subprocess.run(["taskkill", "/PID", str(proc.pid)],
                   capture_output=True, encoding="gbk", errors="replace")
    time.sleep(3)
    subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"],
                   capture_output=True, encoding="gbk", errors="replace")
log("E2E_COMBO_DONE")
