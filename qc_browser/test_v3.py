# -*- coding: utf-8 -*-
"""v3 插件端到端测试：多选2个合规视频 -> 插件应串行上传 -> 自动点确定"""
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
  const c = document.querySelector('.oc-create-material-submit-bar-count');
  const btns = Array.from(document.querySelectorAll('button'))
    .map(b => ({t:(b.textContent||'').trim(), dis: !!b.disabled || String(b.className).includes('disabled')}))
    .filter(b => b.t === '确定');
  return {
    panel: !!p,
    state: p ? (document.getElementById('qcsu-state')||{}).textContent : null,
    queue: p ? (document.getElementById('qcsu-queue')||{}).textContent : null,
    log: p ? (document.getElementById('qcsu-log')||{}).textContent : null,
    count: c ? c.textContent.trim() : null,
    confirms: btns
  };
}"""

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
        btn = page.locator("button:has-text('上传视频')").first
        btn.wait_for(state="visible", timeout=90000)
        btn.click(timeout=10000)
        time.sleep(3)

        # 点"点击上传" -> 插件接管 -> 弹我们自己的多选框
        with page.expect_file_chooser(timeout=20000) as fc:
            page.get_by_text("点击上传").first.click()
        chooser = fc.value
        log("CHOOSER multiple=" + str(chooser.is_multiple()))
        chooser.set_files([F1, F2])
        log("TWO_FILES_SET (ok_test.mp4, ok_test2.mp4)")

        seen = set()
        for i in range(70):
            time.sleep(4)
            st = page.evaluate(PANEL)
            key = json.dumps(st, ensure_ascii=False)
            if key not in seen:
                seen.add(key)
                log(f"T{i*4}s " + json.dumps(st, ensure_ascii=False))
            if i in (2, 6, 12, 20):
                shot(page, f"p{i}_v3.png")
            # 结束条件：已选择达到2且队列清零
            if st.get("count") and "2/100" in st["count"] and (st.get("queue") or "").find("队列 0") > -1:
                log("ALL_DONE")
                break
        shot(page, "p_final_v3.png")
        log("E2E_V3_DONE")
    except Exception:
        log("ERR " + traceback.format_exc())
        shot(page, "p_error_v3.png")
    time.sleep(20)
    ctx.close()
