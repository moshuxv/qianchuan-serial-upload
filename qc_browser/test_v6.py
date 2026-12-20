# -*- coding: utf-8 -*-
"""v6 测试：一个一个地添加视频（模拟用户实际操作）
1. 清历史状态
2. 页面"点击上传"选第1个 -> 上传中
3. 上传中通过面板"＋添加视频"选第2个 -> 应该入队（队列界面能看到）
4. 验证两个都上传成功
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
    qlist: p ? (document.getElementById('qcsu-qlist')||{}).innerText : null,
    prog: p ? (document.getElementById('qcsu-prog')||{}).textContent : null,
    log: p ? (document.getElementById('qcsu-log')||{}).textContent : null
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

        # --- 第 1 个：走页面"点击上传" ---
        with page.expect_file_chooser(timeout=20000) as fc:
            page.get_by_text("点击上传").first.click()
        fc.value.set_files([F1])
        log("FILE1_SET via 点击上传")

        # 等第1个开始上传
        t0 = time.time()
        while time.time() - t0 < 60:
            st = page.evaluate(PANEL)
            if st.get("log") and "上传中：ok_test.mp4" in st["log"]:
                log("FILE1_UPLOADING " + json.dumps(st, ensure_ascii=False))
                break
            time.sleep(1)

        # --- 第 2 个：上传中，通过面板"＋添加视频"（验证不依赖页面区域 + 入队） ---
        with page.expect_file_chooser(timeout=20000) as fc2:
            page.click("#qcsu-add", timeout=10000)
        fc2.value.set_files([F2])
        log("FILE2_SET via panel ＋添加视频")
        time.sleep(2)
        st = page.evaluate(PANEL)
        log("AFTER_ADD2 " + json.dumps(st, ensure_ascii=False))
        shot(page, "v6_after_add2.png")

        # --- 等两个都传完 ---
        done = False
        seen = set()
        for i in range(120):
            time.sleep(2)
            st = page.evaluate(PANEL)
            key = json.dumps(st, ensure_ascii=False)
            if key not in seen:
                seen.add(key)
                log(f"T{i*2}s " + json.dumps(st, ensure_ascii=False))
            if "🎉" in (st.get("log") or "") or ("已成功 2" in (st.get("queue") or "") and "队列 0" in (st.get("queue") or "")):
                done = True
                break
        shot(page, "v6_final.png")
        lg = st.get("log") or ""
        log(f"VERIFY done={done} f1_done={'完成：ok_test.mp4' in lg} f2_done={'完成：ok_test2.mp4' in lg}")
        log("PASS" if (done and "完成：ok_test.mp4" in lg and "完成：ok_test2.mp4" in lg) else "FAIL")
        log("E2E_V6_DONE")
    except Exception:
        log("ERR " + traceback.format_exc())
        shot(page, "v6_error.png")
    time.sleep(10)
    ctx.close()
