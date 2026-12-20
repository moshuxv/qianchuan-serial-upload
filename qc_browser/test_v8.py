# -*- coding: utf-8 -*-
"""v8 测试：
1. 无效视频（尺寸不合规）→ 应在远小于60秒内判为失败、不重试、继续下一个（修卡死bug）
2. 合规视频接着自动上传成功并自动点确定
3. UI 检查：无"＋添加视频"、无勾选框、暂停/继续同一按钮、上传中的行有移除按钮
4. 移除上传中的文件 → 放弃当前并结束
"""
import os, json, time, traceback
from playwright.sync_api import sync_playwright

URL = ("https://qianchuan.jinritemai.com/tools/creative-management/video-library"
       "?aavid=1878397020984457&x_tt_random=1794387224240")
BASE = os.path.dirname(os.path.abspath(__file__))
USER_DATA = os.path.join(BASE, "browser_profile")
EXT = os.path.join(os.path.dirname(BASE), "qianchuan-serial-upload")
F_BAD = os.path.join(BASE, "test_video.mp4")   # 无效mp4：触发"尺寸不符合规范"
F_OK = os.path.join(BASE, "ok_test.mp4")       # 合规
F_OK2 = os.path.join(BASE, "ok_test2.mp4")     # 合规（用于测移除）

def log(m): print(m, flush=True)

def shot(page, name):
    try:
        page.screenshot(path=os.path.join(BASE, "shots", name)); log(f"SHOT:{name}")
    except Exception:
        pass

PANEL = """() => {
  const g = (id) => { const e = document.getElementById(id); return e ? e.textContent : null; };
  const toggle = document.getElementById('qcsu-toggle');
  const rows = Array.from(document.querySelectorAll('#qcsu-qlist .qcsu-qrow')).map(r => ({
    text: (r.innerText||'').replace(/\\s+/g,' ').trim(),
    hasRm: !!r.querySelector('.qcsu-qrm')
  }));
  return {
    panel: !!document.getElementById('qcsu-panel'),
    state: g('qcsu-state'), queue: g('qcsu-queue'), prog: g('qcsu-prog'), eta: g('qcsu-eta'),
    toggle: toggle ? toggle.textContent : null,
    hasAddBtn: !!document.getElementById('qcsu-add'),
    hasStopall: !!document.getElementById('qcsu-stopall'),
    hasCheckbox: !!document.getElementById('qcsu-perfile'),
    rows, log: g('qcsu-log')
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

with sync_playwright() as p:
    ctx = p.chromium.launch_persistent_context(
        USER_DATA, headless=False, viewport={"width": 1500, "height": 950},
        args=[f"--disable-extensions-except={EXT}", f"--load-extension={EXT}",
              "--disable-features=DisableLoadExtensionCommandLineSwitch"])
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

        # --- UI 基线检查 ---
        st = page.evaluate(PANEL)
        log("UI0 " + json.dumps({k: st[k] for k in ("panel","toggle","hasAddBtn","hasStopall","hasCheckbox","rows")}, ensure_ascii=False))

        # --- 1) 先加坏文件 ---
        with page.expect_file_chooser(timeout=20000) as fc:
            page.get_by_text("点击上传").first.click()
        fc.value.set_files([F_BAD])
        log("BAD_FILE_SET")

        # 等失败判定（应远快于60秒）
        t0 = time.time()
        fail_seen = False
        while time.time() - t0 < 55:
            time.sleep(2)
            st = page.evaluate(PANEL)
            lg = st.get("log") or ""
            if "未通过千川校验" in lg:
                fail_seen = True
                log(f"FAIL_DETECTED_AT {round(time.time()-t0)}s")
                break
        st = page.evaluate(PANEL)
        log("AFTER_BAD " + json.dumps({k: st[k] for k in ("state","queue","log")}, ensure_ascii=False))
        shot(page, "v8_after_bad.png")

        # --- 2) 加好文件，应自动继续 ---
        with page.expect_file_chooser(timeout=20000) as fc2:
            page.get_by_text("点击上传").first.click()
        fc2.value.set_files([F_OK])
        log("OK_FILE_SET")

        done_ok = False
        t1 = time.time()
        last = None
        while time.time() - t1 < 180:
            time.sleep(2)
            st = page.evaluate(PANEL)
            key = json.dumps({k: st[k] for k in ("state","queue","eta")}, ensure_ascii=False)
            if key != last:
                last = key
                log(f"T{round(time.time()-t1)}s " + key)
            lg = st.get("log") or ""
            if "完成：ok_test.mp4" in lg:
                done_ok = True
                break
        shot(page, "v8_after_ok.png")

        # --- 3) UI：上传中的行也有移除按钮（先重开上传弹窗：上一步点确定后抽屉已关闭） ---
        page.locator("button:has-text('上传视频')").first.click(timeout=10000)
        time.sleep(3)
        with page.expect_file_chooser(timeout=20000) as fc3:
            page.get_by_text("点击上传").first.click()
        fc3.value.set_files([F_OK2])
        log("OK2_FILE_SET")
        time.sleep(4)
        st = page.evaluate(PANEL)
        log("UI_DURING_UPLOAD " + json.dumps({k: st[k] for k in ("state","toggle","rows")}, ensure_ascii=False))
        cur_has_rm = bool(st["rows"]) and all(r["hasRm"] for r in st["rows"])

        # --- 4) 暂停/继续切换 ---
        page.click("#qcsu-toggle", timeout=5000)
        time.sleep(1)
        t1b = page.evaluate(PANEL).get("toggle")
        page.click("#qcsu-toggle", timeout=5000)
        time.sleep(1)
        t2b = page.evaluate(PANEL).get("toggle")
        log(f"TOGGLE {t1b} -> {t2b}")

        # --- 5) 移除上传中的文件 ---
        t2 = time.time()
        rm = page.locator("#qcsu-qlist .qcsu-qrow").first.locator(".qcsu-qrm").first
        rm.click(timeout=5000)
        log("REMOVE_CURRENT_CLICKED")
        removed = False
        while time.time() - t2 < 60:
            time.sleep(2)
            st = page.evaluate(PANEL)
            lg = st.get("log") or ""
            if "已移除" in lg and "ok_test2" in lg:
                removed = True
                break
        time.sleep(3)
        st = page.evaluate(PANEL)
        log("AFTER_REMOVE " + json.dumps({k: st[k] for k in ("state","queue")}, ensure_ascii=False))
        shot(page, "v8_final.png")

        lg = st.get("log") or ""
        no_reload = "刷新页面重传" not in lg and "60 秒完全没动静" not in lg
        log(f"VERIFY fail_seen={fail_seen} done_ok={done_ok} cur_has_rm={cur_has_rm} toggle={t1b}/{t2b} removed={removed} no_reload={no_reload}")
        log(f"FULLLOG {lg}")
        ok = fail_seen and done_ok and cur_has_rm and removed and no_reload and t1b == "继续" and t2b == "暂停"
        log("PASS" if ok else "FAIL")
        log("E2E_V8_DONE")
    except Exception:
        log("ERR " + traceback.format_exc())
        shot(page, "v8_error.png")
    time.sleep(8)
    ctx.close()
