# -*- coding: utf-8 -*-
"""v5 插件端到端测试（干净状态版）：
1. 清掉历史 localStorage/IDB 状态
2. 多选2个视频串行上传，第1个传完自动点确定入库
3. 第2个上传中途 -> page.reload() 模拟卡住刷新
4. 验证：自动续传只传 ok_test2.mp4 一次；ok_test.mp4 不重复上传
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
  return {
    panel: !!p,
    state: p ? (document.getElementById('qcsu-state')||{}).textContent : null,
    queue: p ? (document.getElementById('qcsu-queue')||{}).textContent : null,
    log: p ? (document.getElementById('qcsu-log')||{}).textContent : null
  };
}"""

CLEAN = """() => {
  localStorage.removeItem('qcsu_uploaded_v5');
  localStorage.removeItem('qcsu_stall_v5');
  return new Promise(res => {
    const rq = indexedDB.deleteDatabase('qcsu');
    rq.onsuccess = rq.onerror = rq.onblocked = () => res(1);
  });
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
        page.evaluate(CLEAN)
        page.reload(wait_until="domcontentloaded", timeout=60000)
        log("STATE_CLEANED")

        btn = page.locator("button:has-text('上传视频')").first
        btn.wait_for(state="visible", timeout=90000)
        btn.click(timeout=10000)
        time.sleep(3)

        with page.expect_file_chooser(timeout=20000) as fc:
            page.get_by_text("点击上传").first.click()
        fc.value.set_files([F1, F2])
        log("TWO_FILES_SET (ok_test.mp4, ok_test2.mp4)")

        # 等第1个完成、第2个开始上传，然后刷新页面模拟卡住
        reloaded = False
        seen = set()
        for i in range(120):
            time.sleep(1.5)
            try:
                st = page.evaluate(PANEL)
            except Exception:
                continue
            key = json.dumps(st, ensure_ascii=False)
            if key not in seen:
                seen.add(key)
                log(f"T{i*1.5:.0f}s " + json.dumps(st, ensure_ascii=False))
            if not reloaded and st.get("log") and "上传中：ok_test2.mp4" in st["log"] \
               and "已成功 1" in (st.get("queue") or ""):
                log(">>> RELOADING PAGE to simulate stall-refresh <<<")
                shot(page, "v5_before_reload.png")
                page.reload(wait_until="commit", timeout=60000)
                reloaded = True
        if not reloaded:
            log("WARN: never reached second upload; abort")
            raise SystemExit(1)

        # 刷新后：等自动续传跑完
        seen = set()
        done = False
        st = {}
        for i in range(150):
            time.sleep(2)
            try:
                st = page.evaluate(PANEL)
            except Exception:
                continue
            key = json.dumps(st, ensure_ascii=False)
            if key not in seen:
                seen.add(key)
                log(f"R{i*2}s " + json.dumps(st, ensure_ascii=False))
            lg = st.get("log") or ""
            if "🎉" in lg:
                done = True
                break
        shot(page, "v5_final.png")

        # 严格校验：刷新后的日志里 ok_test2 只完成一次；ok_test 完全没再传
        lg = st.get("log") or ""
        n_f2 = lg.count("✅ 完成：ok_test2.mp4")
        n_f1 = lg.count("上传中：ok_test.mp4")
        log(f"VERIFY done={done} f2_completions={n_f2} f1_reuploads={n_f1}")
        if done and n_f2 == 1 and n_f1 == 0:
            log("PASS: resume uploaded remaining file once, no duplicates")
        else:
            log("FAIL: check numbers above")
        log("E2E_V5_DONE")
    except SystemExit:
        raise
    except Exception:
        log("ERR " + traceback.format_exc())
        shot(page, "v5_error.png")
    time.sleep(10)
    ctx.close()
