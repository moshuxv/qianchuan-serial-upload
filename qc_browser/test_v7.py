# -*- coding: utf-8 -*-
"""v7 测试：预估剩余时间显示
1. 清历史状态
2. 页面"点击上传"选第1个 -> 上传中 -> 面板应显示"⏳ 预估剩余：..."
3. 上传中通过面板"＋添加视频"加第2个 -> 队列 2 个，剩余时间应随之变化
4. 两个都传完 -> 面板 eta 清空
"""
import os, json, time, traceback
from playwright.sync_api import sync_playwright

URL = ("https://qianchuan.jinritemai.com/tools/creative-management/video-library"
       "?aavid=1878397020984457&x_tt_random=1794387224240")
BASE = os.path.dirname(os.path.abspath(__file__))
USER_DATA = os.path.join(BASE, "browser_profile")
EXT = os.path.join(os.path.dirname(BASE), "qianchuan-serial-upload")
F1 = os.path.join(BASE, "ok_test.mp4")
F2 = os.path.join(BASE, "ok_test2.mp4")

def log(m): print(m, flush=True)

def shot(page, name):
    try:
        page.screenshot(path=os.path.join(BASE, "shots", name))
        log(f"SHOT:{name}")
    except Exception:
        pass

PANEL = """() => {
  const p = document.getElementById('qcsu-panel');
  const g = (id) => { const e = document.getElementById(id); return e ? e.textContent : null; };
  return {
    panel: !!p,
    state: g('qcsu-state'),
    queue: g('qcsu-queue'),
    prog: g('qcsu-prog'),
    eta: g('qcsu-eta'),
    qlist: p ? (document.getElementById('qcsu-qlist')||{}).innerText : null,
    log: g('qcsu-log')
  };
}"""

CLEAN = """() => {
  localStorage.removeItem('qcsu_uploaded_v6');
  localStorage.removeItem('qcsu_stall_v6');
  return new Promise(res => {
    const rq = indexedDB.deleteDatabase('qcsu');
    rq.onsuccess = rq.onerror = rq.onblocked = () => res(1);
  });
}"""

eta_seen = []
with sync_playwright() as p:
    ctx = p.chromium.launch_persistent_context(
        USER_DATA, headless=False, viewport={"width": 1500, "height": 950},
        args=[
            f"--disable-extensions-except={EXT}",
            f"--load-extension={EXT}",
            "--disable-features=DisableLoadExtensionCommandLineSwitch",
        ])
    page = ctx.pages[0] if ctx.pages else ctx.new_page()
    try:
        page.goto(URL, wait_until="domcontentloaded", timeout=60000)
        page.evaluate(CLEAN)
        page.reload(wait_until="domcontentloaded", timeout=60000)
        log("STATE_CLEANED")

        btn = page.locator("button:has-text('上传视频')").first
        btn.wait_for(state="visible", timeout=90000)
        btn.click(timeout=10000)
        time.sleep(3)

        # --- 第 1 个 ---
        with page.expect_file_chooser(timeout=20000) as fc:
            page.get_by_text("点击上传").first.click()
        fc.value.set_files([F1])
        log("FILE1_SET")

        # 采样面板（重点看 eta）
        def sample(tag, seconds):
            t0 = time.time()
            while time.time() - t0 < seconds:
                st = page.evaluate(PANEL)
                eta = st.get("eta") or ""
                if eta and eta not in eta_seen:
                    eta_seen.append(eta)
                    log(f"ETA[{tag}] {eta}  | state={st.get('state')}")
                time.sleep(2)
            return page.evaluate(PANEL)

        st = sample("f1", 70)   # 覆盖 60 秒刷新点
        log("AFTER_F1_PHASE " + json.dumps(st, ensure_ascii=False))
        shot(page, "v7_f1.png")

        # --- 第 2 个：上传中通过面板添加（剩余时间应重新计算） ---
        with page.expect_file_chooser(timeout=20000) as fc2:
            page.click("#qcsu-add", timeout=10000)
        fc2.value.set_files([F2])
        log("FILE2_SET via panel")
        time.sleep(2)
        st = page.evaluate(PANEL)
        log("AFTER_ADD2 " + json.dumps(st, ensure_ascii=False))
        shot(page, "v7_after_add2.png")

        # --- 等两个都传完 ---
        done = False
        seen = set()
        for i in range(180):
            time.sleep(2)
            st = page.evaluate(PANEL)
            eta = st.get("eta") or ""
            if eta and eta not in eta_seen:
                eta_seen.append(eta)
                log(f"ETA[run] {eta} | {st.get('queue')}")
            key = json.dumps({k: st.get(k) for k in ("state", "queue", "qlist")}, ensure_ascii=False)
            if key not in seen:
                seen.add(key)
                log(f"T{i*2}s " + key)
            q = st.get("queue") or ""
            if "已成功 2" in q and "队列 0" in q:
                done = True
                break
        shot(page, "v7_final.png")
        st = page.evaluate(PANEL)
        lg = st.get("log") or ""
        log("FINAL " + json.dumps({k: st.get(k) for k in ("state", "queue", "eta")}, ensure_ascii=False))
        log(f"VERIFY done={done} f1={'完成：ok_test.mp4' in lg} f2={'完成：ok_test2.mp4' in lg} eta_seen={len(eta_seen)}")
        real_eta = [e for e in eta_seen if "约" in e]
        log("REAL_ETA_SAMPLES " + json.dumps(real_eta, ensure_ascii=False))
        ok = done and "完成：ok_test.mp4" in lg and "完成：ok_test2.mp4" in lg and len(real_eta) >= 1
        log("PASS" if ok else "FAIL")
        log("E2E_V7_DONE")
    except Exception:
        log("ERR " + traceback.format_exc())
        shot(page, "v7_error.png")
    time.sleep(8)
    ctx.close()
