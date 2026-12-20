# -*- coding: utf-8 -*-
"""v10 测试：上行限速滑块

设置 speedLimitKBs=100，传 ok_test3.mp4（3.3MB）。
预期：
1. tos 上传请求（tos-d-cm-hl.snssdk.com）耗时 >= 25s（不限速基线约 3s，100KB/s 理论 33s）
2. 依然上传成功入库（CDP 整形不影响正确性）
3. 全程无"卡住"误判（CDP 平滑整形，进度持续更新）
4. 面板滑块显示 100 KB/s
"""
import os, json, time, traceback
from playwright.sync_api import sync_playwright

URL = ("https://qianchuan.jinritemai.com/tools/creative-management/video-library"
       "?aavid=1878397020984457&x_tt_random=1794387224240")
BASE = os.path.dirname(os.path.abspath(__file__))
USER_DATA = os.path.join(BASE, "browser_profile")
EXT = os.path.join(os.path.dirname(BASE), "qianchuan-serial-upload")
F = os.path.join(BASE, "ok_test3.mp4")
LIMIT_KBS = 100

def log(m): print(m, flush=True)

def shot(page, name):
    try:
        page.screenshot(path=os.path.join(BASE, "shots", name)); log(f"SHOT:{name}")
    except Exception:
        pass

PANEL = """() => {
  const g = (id) => { const e = document.getElementById(id); return e ? e.textContent : null; };
  const s = document.getElementById('qcsu-speed');
  return { state: g('qcsu-state'), queue: g('qcsu-queue'), eta: g('qcsu-eta'),
    speedVal: g('qcsu-speedval'), speedVal_: s ? s.value : null,
    pctVar: s ? s.style.getPropertyValue('--qcsu-pct') : null, log: g('qcsu-log') };
}"""

UPLOADED = "()=>{try{return JSON.parse(localStorage.getItem('qcsu_uploaded_v6')||'[]').length}catch(e){return -1}}"

CLEAN = """() => {
  localStorage.removeItem('qcsu_uploaded_v6');
  localStorage.removeItem('qcsu_stall_v6');
  localStorage.removeItem('qcsu_cycle_note_v9');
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
    tos_reqs = []
    page.on("request", lambda r: tos_reqs.append({"t0": time.time(), "url": r.url})
            if "tos-" in r.url and "/upload/" in r.url else None)
    tos_done = []
    page.on("response", lambda r: tos_done.append({"t1": time.time(), "status": r.status})
            if "tos-" in r.url and "/upload/" in r.url else None)
    try:
        page.goto(URL, wait_until="domcontentloaded", timeout=60000)
        page.evaluate(CLEAN)
        page.evaluate("""(kbs) => localStorage.setItem('qcsu_cfg_v6', JSON.stringify(
            {enabled: true, retryMax: 2, refreshEvery: 0, heapLimitMB: 0, speedLimitKBs: kbs}))""", LIMIT_KBS)
        page.reload(wait_until="domcontentloaded", timeout=60000)
        log(f"STATE_CLEANED speedLimitKBs={LIMIT_KBS}")

        btn = page.locator("button:has-text('上传视频')").first
        btn.wait_for(state="visible", timeout=90000)
        btn.click(timeout=10000)
        time.sleep(3)
        st = page.evaluate(PANEL)
        log("UI0 " + json.dumps({k: st[k] for k in ("speedVal", "speedVal_", "pctVar")}, ensure_ascii=False))
        shot(page, "v10_slider.png")
        time.sleep(3)
        r0 = page.evaluate("()=>window.__qcsuSpeedResult")
        log("SPEED_RESULT_AFTER_LOAD " + json.dumps(r0, ensure_ascii=False))

        with page.expect_file_chooser(timeout=20000) as fc:
            page.get_by_text("点击上传").first.click()
        fc.value.set_files([F])
        log(f"FILE_SET size={os.path.getsize(F)} limit={LIMIT_KBS}KB/s")
        t0 = time.time()
        ups = 0
        last = ""
        stall_seen = False
        while time.time() - t0 < 420:
            time.sleep(3)
            try:
                st = page.evaluate(PANEL)
                ups = page.evaluate(UPLOADED)
            except Exception:
                continue
            lg = st.get("log") or ""
            if "完全没动静" in lg or "卡住" in lg:
                stall_seen = True
            line = f"T{int(time.time()-t0)}s up={ups} state={st.get('state')} eta={st.get('eta')}"
            if line[len("Txxx "):] != last:
                last = line[len("Txxx "):]
                log(line)
            if ups >= 1 and ("队列处理完毕" in lg or "完成：ok_test3" in lg):
                log("DONE")
                break
        # 上传请求耗时
        dur = None
        if tos_reqs and tos_done:
            dur = tos_done[0]["t1"] - tos_reqs[0]["t0"]
            log(f"TOS_DURATION {round(dur,1)}s status={tos_done[0]['status']}")
        else:
            log(f"TOS_CAPTURED req={len(tos_reqs)} resp={len(tos_done)}")
        time.sleep(3)
        try:
            st = page.evaluate(PANEL)
            r3 = page.evaluate("()=>window.__qcsuSpeedResult")
        except Exception:
            st = {}
            r3 = None
        log("SPEED_RESULT_FINAL " + json.dumps(r3, ensure_ascii=False))
        shot(page, "v10_final.png")
        log(f"VERIFY dur={None if dur is None else round(dur,1)}s uploaded={ups} stall_seen={stall_seen}")
        log(f"FINAL {json.dumps(st, ensure_ascii=False)[:800]}")
        ok = (dur is not None and dur >= 25 and ups >= 1 and not stall_seen
              and tos_done and tos_done[0]["status"] in (200, 2, 204))
        log("PASS" if ok else "FAIL")
        log("E2E_V10_DONE")
    except Exception:
        log("ERR " + traceback.format_exc())
        shot(page, "v10_error.png")
    time.sleep(8)
    ctx.close()
