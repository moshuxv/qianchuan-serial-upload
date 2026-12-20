# -*- coding: utf-8 -*-
"""对照实验 3：扩展 chrome.debugger 设置限速后，实测上传耗时

流程：加载扩展 → 页面加载完成 → postMessage kbs=100（等 ok 反馈）→ 原生点击上传 → 测 tos 耗时。
- 若 ~45s：chrome.debugger 有效 → test_v10 失败另有原因（时机/会话丢失）
- 若 ~3s：chrome.debugger 的 emulate 在此环境无效 → 换实现
注意：扩展接管文件选择会走插件串行上传，同样发单个 tos 请求，耗时可比。
"""
import os, json, time, traceback
from playwright.sync_api import sync_playwright

URL = ("https://qianchuan.jinritemai.com/tools/creative-management/video-library"
       "?aavid=1878397020984457&x_tt_random=1794387224240")
BASE = os.path.dirname(os.path.abspath(__file__))
USER_DATA = os.path.join(BASE, "browser_profile")
EXT = os.path.join(os.path.dirname(BASE), "qianchuan-serial-upload")
F = os.path.join(BASE, "ok_test3.mp4")

def log(m): print(m, flush=True)

with sync_playwright() as p:
    ctx = p.chromium.launch_persistent_context(
        USER_DATA, headless=False, viewport={"width": 1500, "height": 950},
        args=[f"--disable-extensions-except={EXT}", f"--load-extension={EXT}",
              "--disable-features=DisableLoadExtensionCommandLineSwitch"])
    page = ctx.pages[0] if ctx.pages else ctx.new_page()
    tos = {"t0": None, "t1": None, "status": None}
    page.on("request", lambda r: tos.update({"t0": time.time()})
            if ("/upload/" in r.url and ("tos-" in r.url or "bytedancevod" in r.url or "snssdk" in r.url)) else None)
    page.on("response", lambda r: tos.update({"t1": time.time(), "status": r.status})
            if ("/upload/" in r.url and ("tos-" in r.url or "bytedancevod" in r.url or "snssdk" in r.url)) else None)
    try:
        page.goto(URL, wait_until="domcontentloaded", timeout=60000)
        page.evaluate("""() => {
          localStorage.removeItem('qcsu_uploaded_v6');
          localStorage.removeItem('qcsu_stall_v6');
          return new Promise(res => {
            const rq = indexedDB.deleteDatabase('qcsu');
            rq.onsuccess = rq.onerror = rq.onblocked = () => res(1);
          });
        }""")
        page.reload(wait_until="domcontentloaded", timeout=60000)
        page.evaluate("()=>window.postMessage({source:'qcsu-main',type:'speed',kbs:100},'*')")
        t0 = time.time()
        r = None
        while time.time() - t0 < 15:
            time.sleep(1)
            r = page.evaluate("()=>window.__qcsuSpeedResult")
            if r:
                break
        log("SPEED_RESULT " + json.dumps(r, ensure_ascii=False))

        btn = page.locator("button:has-text('上传视频')").first
        btn.wait_for(state="visible", timeout=90000)
        btn.click(timeout=10000)
        time.sleep(3)
        with page.expect_file_chooser(timeout=20000) as fc:
            page.get_by_text("点击上传").first.click()
        fc.value.set_files([F])
        log(f"FILE_SET size={os.path.getsize(F)}")
        t1 = time.time()
        last = ""
        while time.time() - t1 < 300:
            time.sleep(5)
            try:
                st = page.evaluate("""() => {
                  const g = (id) => { const e = document.getElementById(id); return e ? e.textContent : null; };
                  const els = Array.from(document.querySelectorAll('div,span'));
                  let prog = '';
                  for (const el of els) {
                    const t = (el.textContent || '').trim();
                    if (/\\d+%$/.test(t) && t.length < 12 && el.getBoundingClientRect().width > 0) { prog = t; break; }
                  }
                  return { state: g('qcsu-state'), q: g('qcsu-queue'), log: (g('qcsu-log') || '').slice(-260), prog };
                }""")
            except Exception:
                continue
            line = json.dumps(st, ensure_ascii=False)
            if line != last:
                last = line
                log(f"T{int(time.time()-t1)}s {line}")
            if "队列处理完毕" in (st.get("log") or "") or "完成：ok_test3" in (st.get("log") or ""):
                log("PLUGIN_DONE")
                break
        if tos.get("t1") and tos.get("t0"):
            dur = tos["t1"] - tos["t0"]
            log(f"TOS_DURATION {round(dur,1)}s status={tos['status']} -> {'LIMITED' if dur >= 25 else 'NOT LIMITED'}")
        else:
            log(f"NO TOS CAPTURED req={tos.get('t0') is not None} resp={tos.get('t1') is not None}")
    except Exception:
        log("ERR " + traceback.format_exc())
    time.sleep(5)
    ctx.close()
