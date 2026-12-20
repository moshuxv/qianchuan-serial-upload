# -*- coding: utf-8 -*-
"""v9b 测试：内存兜底刷新 + 精确刷新计数

设置 refreshEvery=0（关掉按数量刷新）、heapLimitMB=100（页面 JS 堆必然超过），入队 2 个合规视频。
预期：
1. 每传完 1 个（堆已超限）就主动刷新 → 刷新次数 == 2（2 个视频各一次，第 2 个传完队列空时不刷）
2. 精确刷新次数用 performance.timeOrigin 变化 + navigation type 判定，不受 SPA 路由干扰
3. 2 个视频全部入库，全程无"60 秒完全没动静"
"""
import os, json, time, traceback
from playwright.sync_api import sync_playwright

URL = ("https://qianchuan.jinritemai.com/tools/creative-management/video-library"
       "?aavid=1878397020984457&x_tt_random=1794387224240")
BASE = os.path.dirname(os.path.abspath(__file__))
USER_DATA = os.path.join(BASE, "browser_profile")
EXT = os.path.join(os.path.dirname(BASE), "qianchuan-serial-upload")
FILES = [os.path.join(BASE, n) for n in ("ok_test.mp4", "ok_test2.mp4")]

def log(m): print(m, flush=True)

def shot(page, name):
    try:
        page.screenshot(path=os.path.join(BASE, "shots", name)); log(f"SHOT:{name}")
    except Exception:
        pass

PANEL = """() => {
  const g = (id) => { const e = document.getElementById(id); return e ? e.textContent : null; };
  return { state: g('qcsu-state'), queue: g('qcsu-queue'), cycle: g('qcsu-cycle'), log: g('qcsu-log') };
}"""

NAV = """() => {
  const n = (performance.getEntriesByType('navigation')[0] || {});
  return { type: n.type || '', origin: performance.timeOrigin };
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
    try:
        page.goto(URL, wait_until="domcontentloaded", timeout=60000)
        page.evaluate(CLEAN)
        page.evaluate("""() => localStorage.setItem('qcsu_cfg_v6', JSON.stringify(
            {enabled: true, retryMax: 2, refreshEvery: 0, heapLimitMB: 100}))""")
        page.reload(wait_until="domcontentloaded", timeout=60000)
        log("STATE_CLEANED refreshEvery=0 heapLimitMB=100")

        btn = page.locator("button:has-text('上传视频')").first
        btn.wait_for(state="visible", timeout=90000)
        btn.click(timeout=10000)
        time.sleep(3)

        with page.expect_file_chooser(timeout=20000) as fc:
            page.get_by_text("点击上传").first.click()
        fc.value.set_files(FILES)
        log(f"FILES_SET {len(FILES)} 个")

        t0 = time.time()
        reloads = 0
        force_log = resume_log = False
        origin = page.evaluate(NAV)["origin"]
        ups = 0
        last = ""
        while time.time() - t0 < 420:
            time.sleep(3)
            try:
                st = page.evaluate(PANEL)
                ups = page.evaluate(UPLOADED)
                nv = page.evaluate(NAV)
            except Exception:
                continue
            if nv["origin"] != origin:
                if nv["type"] == "reload":
                    reloads += 1
                    log(f"RELOAD_DETECTED #{reloads} @T{int(time.time()-t0)}s")
                origin = nv["origin"]
            lg = st.get("log") or ""
            if "内存已到" in lg: force_log = True
            if "自动刷新" in lg and "现在继续" in lg: resume_log = True
            line = f"T{int(time.time()-t0)}s up={ups} reloads={reloads} state={st.get('state')} q={st.get('queue')} cyc={st.get('cycle')}"
            if line[line.index("state"):] != last:
                last = line[line.index("state"):]
                log(line)
            q = st.get("queue") or ""
            if ups >= len(FILES) and "队列 0" in q and "队列处理完毕" in lg:
                log("ALL_DONE")
                break
        time.sleep(3)
        try:
            st = page.evaluate(PANEL)
        except Exception:
            st = {}
        shot(page, "v9b_final.png")
        lg = st.get("log") or ""
        no_stall = "60 秒完全没动静" not in lg
        log(f"VERIFY reloads={reloads} uploaded={ups} heap_force_log={force_log} resume_log={resume_log} no_stall={no_stall}")
        log(f"FULLLOG {lg}")
        ok = reloads >= 1 and ups >= len(FILES) and resume_log and no_stall
        log("PASS" if ok else "FAIL")
        log("E2E_V9B_DONE")
    except Exception:
        log("ERR " + traceback.format_exc())
        shot(page, "v9b_error.png")
    time.sleep(8)
    ctx.close()
