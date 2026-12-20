# -*- coding: utf-8 -*-
"""v9.1 测试：去掉 chip + 手动立即刷新按钮 + 日志/进度跨刷新保留

流程：
1. 清状态，refreshEvery=2、heapLimitMB=0
2. 面板 UI 检查：cycle chip 不存在、"立即刷新"按钮存在
3. 入队 3 个视频 → 第 2 个传完点确定后自动刷新 → 续传第 3 个
4. 刷新后验证：日志保留（含刷新前的"✅ 完成"行）、计数保留（已成功 2）
5. 全部传完后点"立即刷新"按钮 → 页面刷新 → 日志含"手动刷新"、计数 3 保留
"""
import os, json, time, traceback
from playwright.sync_api import sync_playwright

URL = ("https://qianchuan.jinritemai.com/tools/creative-management/video-library"
       "?aavid=1878397020984457&x_tt_random=1794387224240")
BASE = os.path.dirname(os.path.abspath(__file__))
USER_DATA = os.path.join(BASE, "browser_profile")
EXT = os.path.join(os.path.dirname(BASE), "qianchuan-serial-upload")
FILES = [os.path.join(BASE, n) for n in ("ok_test.mp4", "ok_test2.mp4", "ok_test3.mp4")]
REFRESH_EVERY = 2

def log(m): print(m, flush=True)

def shot(page, name):
    try:
        page.screenshot(path=os.path.join(BASE, "shots", name)); log(f"SHOT:{name}")
    except Exception:
        pass

PANEL = """() => {
  const g = (id) => { const e = document.getElementById(id); return e ? e.textContent : null; };
  const cyc = document.getElementById('qcsu-cycle');
  const rnb = document.getElementById('qcsu-refresh-now');
  const rows = Array.from(document.querySelectorAll('#qcsu-qlist .qcsu-qrow')).map(r => ({
    text: (r.innerText||'').replace(/\\s+/g,' ').trim()
  }));
  return {
    panel: !!document.getElementById('qcsu-panel'),
    cycleChip: cyc ? cyc.textContent : null,
    refreshBtn: rnb ? (rnb.textContent || '') : null,
    refreshBtnVisible: rnb ? (rnb.getBoundingClientRect().width > 0) : false,
    state: g('qcsu-state'), queue: g('qcsu-queue'), eta: g('qcsu-eta'),
    rows, log: g('qcsu-log')
  };
}"""

UPLOADED = "()=>{try{return JSON.parse(localStorage.getItem('qcsu_uploaded_v6')||'[]').length}catch(e){return -1}}"

CLEAN = """() => {
  ['qcsu_uploaded_v6','qcsu_stall_v6','qcsu_cycle_note_v9','qcsu_log_v91','qcsu_prog_v91']
    .forEach(k => localStorage.removeItem(k));
  return new Promise(res => {
    const rq = indexedDB.deleteDatabase('qcsu');
    rq.onsuccess = rq.onerror = rq.onblocked = () => res(1);
  });
}"""

navs = []
with sync_playwright() as p:
    ctx = p.chromium.launch_persistent_context(
        USER_DATA, headless=False, viewport={"width": 1500, "height": 950},
        args=[f"--disable-extensions-except={EXT}", f"--load-extension={EXT}",
              "--disable-features=DisableLoadExtensionCommandLineSwitch"])
    page = ctx.pages[0] if ctx.pages else ctx.new_page()
    page.on("framenavigated", lambda f: navs.append(f.url) if f == page.main_frame else None)
    try:
        page.goto(URL, wait_until="domcontentloaded", timeout=60000)
        page.evaluate(CLEAN)
        page.evaluate("""(every) => localStorage.setItem('qcsu_cfg_v6', JSON.stringify(
            {enabled: true, retryMax: 2, refreshEvery: every, heapLimitMB: 0}))""", REFRESH_EVERY)
        page.reload(wait_until="domcontentloaded", timeout=60000)
        log(f"STATE_CLEANED refreshEvery={REFRESH_EVERY}")

        btn = page.locator("button:has-text('上传视频')").first
        btn.wait_for(state="visible", timeout=90000)
        btn.click(timeout=10000)
        time.sleep(3)

        navs.clear()
        with page.expect_file_chooser(timeout=20000) as fc:
            page.get_by_text("点击上传").first.click()
        fc.value.set_files(FILES)
        log(f"FILES_SET {len(FILES)} 个")
        time.sleep(2)

        # 面板在点击上传区后才创建，此时检查 UI
        st = page.evaluate(PANEL)
        log("UI0 " + json.dumps({k: st[k] for k in ("panel", "cycleChip", "refreshBtn", "refreshBtnVisible", "queue")}, ensure_ascii=False))
        ui_ok = st["cycleChip"] is None and st["refreshBtn"] == "立即刷新" and st["refreshBtnVisible"]
        log("UI_CHECK " + ("PASS" if ui_ok else "FAIL"))

        # 阶段 1：自动刷新（第 2 个传完后）+ 日志/计数保留 + 续传第 3 个
        t0 = time.time()
        auto_done = all_done = False
        resume_seen = preserved_log = preserved_count = False
        ups = 0
        last_line = ""
        while time.time() - t0 < 480:
            time.sleep(3)
            try:
                st = page.evaluate(PANEL)
                ups = page.evaluate(UPLOADED)
            except Exception:
                continue
            lg = st.get("log") or ""
            q = st.get("queue") or ""
            if "自动刷新" in lg and "现在继续" in lg:
                resume_seen = True
                # 刷新后的日志应包含刷新前的完成记录；计数应保留
                if "✅ 完成" in lg:
                    preserved_log = True
                if "已成功 2" in q:
                    preserved_count = True
                shot(page, "v91_after_auto_reload.png")
            if ups >= len(FILES) and "队列 0" in q and "队列处理完毕" in lg:
                all_done = True
                log("ALL_DONE")
                break
            line = f"T{int(time.time()-t0)}s navs={len(navs)} up={ups} state={st.get('state')} q={q}"
            if line[line.index("state"):] != last_line:
                last_line = line[line.index("state"):]
                log(line)
        auto_ok = resume_seen and preserved_log and preserved_count and all_done and ups >= 3
        log(f"AUTO_PHASE resume={resume_seen} logKept={preserved_log} countKept={preserved_count} "
            f"allDone={all_done} uploaded={ups} -> {'PASS' if auto_ok else 'FAIL'}")
        log(f"POST_AUTO_LOG {st.get('log')}")
        shot(page, "v91_all_done.png")

        # 阶段 2：手动"立即刷新"按钮 → 页面刷新 → 日志/计数保留
        try:
            page.evaluate("()=>document.getElementById('qcsu-refresh-now').click()")
            log("MANUAL_CLICK sent")
        except Exception:
            page.get_by_text("立即刷新").first.click()
            log("MANUAL_CLICK ui")
        time.sleep(12)   # 等刷新完成 + 面板重建
        st2 = page.evaluate(PANEL)
        lg2 = st2.get("log") or ""
        q2 = st2.get("queue") or ""
        # 刷新后面板日志应同时含：刷新前的"手动刷新"提示 + 刷新后的续传提示 + 历史完成记录
        manual_log = "手动刷新页面" in lg2 and "上次因「手动刷新」自动刷新" in lg2
        manual_keep = "✅ 完成" in lg2 and "已成功 3" in q2
        shot(page, "v91_after_manual.png")
        manual_ok = manual_log and manual_keep
        log(f"MANUAL_PHASE logShown={manual_log} kept={manual_keep} "
            f"-> {'PASS' if manual_ok else 'FAIL'}")
        log(f"POST_MANUAL_LOG {lg2}")
        log(f"POST_MANUAL_QUEUE {q2}")

        ok = ui_ok and auto_ok and manual_ok
        log("PASS" if ok else "FAIL")
        log("E2E_V91_DONE")
    except Exception:
        log("ERR " + traceback.format_exc())
        shot(page, "v91_error.png")
    time.sleep(8)
    ctx.close()
