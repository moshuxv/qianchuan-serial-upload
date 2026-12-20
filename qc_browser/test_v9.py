# -*- coding: utf-8 -*-
"""v9 测试：周期刷新（防浏览器崩溃）

设置 refreshEvery=2、heapLimitMB=0（关掉内存兜底干扰），入队 3 个合规视频。
预期：
1. 传完第 2 个后，插件在两个文件之间自动刷新页面（日志"♻️ 已连续传完 2 个"）
2. 刷新次数 >= 1，且不是"卡住刷新"（日志无"60 秒完全没动静"）
3. 刷新后自动续传（日志"上次因…自动刷新…现在继续" + "自动续传开始"）
4. 最终 3 个视频全部入库（localStorage 已上传指纹 = 3），队列清空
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
  const rows = Array.from(document.querySelectorAll('#qcsu-qlist .qcsu-qrow')).map(r => ({
    text: (r.innerText||'').replace(/\\s+/g,' ').trim()
  }));
  return {
    panel: !!document.getElementById('qcsu-panel'),
    state: g('qcsu-state'), queue: g('qcsu-queue'), eta: g('qcsu-eta'),
    cycle: g('qcsu-cycle'), rows, log: g('qcsu-log')
  };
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
        # 关掉内存兜底，只验证"按数量刷新"
        page.evaluate("""(every) => localStorage.setItem('qcsu_cfg_v6', JSON.stringify(
            {enabled: true, retryMax: 2, refreshEvery: every, heapLimitMB: 0}))""", REFRESH_EVERY)
        page.reload(wait_until="domcontentloaded", timeout=60000)
        log(f"STATE_CLEANED refreshEvery={REFRESH_EVERY}")

        btn = page.locator("button:has-text('上传视频')").first
        btn.wait_for(state="visible", timeout=90000)
        btn.click(timeout=10000)
        time.sleep(3)

        st = page.evaluate(PANEL)
        log("UI0 " + json.dumps({k: st[k] for k in ("panel", "cycle", "queue")}, ensure_ascii=False))

        navs.clear()
        with page.expect_file_chooser(timeout=20000) as fc:
            page.get_by_text("点击上传").first.click()
        fc.value.set_files(FILES)
        log(f"FILES_SET {len(FILES)} 个")

        t0 = time.time()
        cycle_log = resume_log = False
        shot_before = shot_after = False
        ups = 0
        last_line = ""
        while time.time() - t0 < 480:
            time.sleep(3)
            try:
                st = page.evaluate(PANEL)
                ups = page.evaluate(UPLOADED)
            except Exception:
                continue          # 刷新瞬间上下文销毁，跳过
            lg = st.get("log") or ""
            if "已连续传完" in lg or "内存已到" in lg:
                cycle_log = True
                if not shot_before:
                    shot(page, "v9_before_reload.png"); shot_before = True
            if "自动刷新" in lg and "现在继续" in lg:
                resume_log = True
                if not shot_after:
                    shot(page, "v9_after_reload.png"); shot_after = True
            line = f"T{int(time.time()-t0)}s navs={len(navs)} up={ups} state={st.get('state')} q={st.get('queue')} cyc={st.get('cycle')}"
            if line[line.index("state"):] != last_line:
                last_line = line[line.index("state"):]
                log(line)
            q = st.get("queue") or ""
            if ups >= len(FILES) and "队列 0" in q and "队列处理完毕" in lg:
                log("ALL_DONE")
                break
        st = page.evaluate(PANEL)
        shot(page, "v9_final.png")
        lg = st.get("log") or ""
        no_stall = "60 秒完全没动静" not in lg
        reloads = max(0, len(navs) - 1)   # 首帧导航不算
        log(f"VERIFY reloads={reloads} navs={len(navs)} uploaded={ups} cycle_log={cycle_log} "
            f"resume_log={resume_log} no_stall={no_stall}")
        log(f"FINAL {json.dumps({k: st[k] for k in ('state','queue','cycle')}, ensure_ascii=False)}")
        log(f"FULLLOG {lg}")
        ok = reloads >= 1 and ups >= len(FILES) and cycle_log and resume_log and no_stall
        log("PASS" if ok else "FAIL")
        log("E2E_V9_DONE")
    except Exception:
        log("ERR " + traceback.format_exc())
        shot(page, "v9_error.png")
    time.sleep(8)
    ctx.close()
