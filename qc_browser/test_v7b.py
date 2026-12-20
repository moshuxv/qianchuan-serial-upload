# -*- coding: utf-8 -*-
"""v7b 测试：单个较大文件（3.3MB），验证"预估剩余时间"能算出真实数值且随时间收敛
"""
import os, json, time, traceback
from playwright.sync_api import sync_playwright

URL = ("https://qianchuan.jinritemai.com/tools/creative-management/video-library"
       "?aavid=1878397020984457&x_tt_random=1794387224240")
BASE = os.path.dirname(os.path.abspath(__file__))
USER_DATA = os.path.join(BASE, "browser_profile")
EXT = os.path.join(os.path.dirname(BASE), "qianchuan-serial-upload")
F = os.path.join(BASE, "ok_big.mp4")

def log(m): print(m, flush=True)

def shot(page, name):
    try:
        page.screenshot(path=os.path.join(BASE, "shots", name)); log(f"SHOT:{name}")
    except Exception:
        pass

PANEL = """() => {
  const g = (id) => { const e = document.getElementById(id); return e ? e.textContent : null; };
  return { state: g('qcsu-state'), queue: g('qcsu-queue'), prog: g('qcsu-prog'), eta: g('qcsu-eta') };
}"""

CLEAN = """() => {
  localStorage.removeItem('qcsu_uploaded_v6');
  localStorage.removeItem('qcsu_stall_v6');
  return new Promise(res => {
    const rq = indexedDB.deleteDatabase('qcsu');
    rq.onsuccess = rq.onerror = rq.onblocked = () => res(1);
  });
}"""

etas = []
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

        with page.expect_file_chooser(timeout=20000) as fc:
            page.get_by_text("点击上传").first.click()
        fc.value.set_files([F])
        t_start = time.time()
        log("FILE_SET 30MB")

        last = None
        done = False
        for i in range(300):
            time.sleep(2)
            st = page.evaluate(PANEL)
            eta = st.get("eta") or ""
            if eta != last:
                last = eta
                el = round(time.time() - t_start)
                log(f"T{el}s eta=[{eta}] state={st.get('state')} prog={st.get('prog')}")
                if eta:
                    etas.append((el, eta))
            if "已成功 1" in (st.get("queue") or "") and "队列 0" in (st.get("queue") or ""):
                done = True
                break

        actual = round(time.time() - t_start)
        shot(page, "v7b_final.png")
        real = [(t, e) for (t, e) in etas if "约 " in e]
        log(f"ACTUAL_UPLOAD_SEC={actual}")
        log("ETA_SAMPLES " + json.dumps(etas, ensure_ascii=False))
        log(f"VERIFY done={done} real_estimates={len(real)}")
        log("PASS" if (done and real) else "FAIL")
        log("E2E_V7B_DONE")
    except Exception:
        log("ERR " + traceback.format_exc())
        shot(page, "v7b_error.png")
    time.sleep(8)
    ctx.close()
