# -*- coding: utf-8 -*-
"""端到端测试：加载插件 -> 模拟一次多选2个文件 -> 观察插件串行接管"""
import os, json, time, traceback
from playwright.sync_api import sync_playwright

URL = ("https://qianchuan.jinritemai.com/tools/creative-management/video-library"
       "?aavid=1878397020984457&x_tt_random=1794387224240")
BASE = os.path.dirname(os.path.abspath(__file__))
USER_DATA = os.path.join(BASE, "browser_profile")
EXT = os.path.join(os.path.dirname(BASE), "qianchuan-serial-upload")
F1 = os.path.join(BASE, "test_video.mp4")
F2 = os.path.join(BASE, "real_test2.mp4")

def log(m): print(m, flush=True)

def shot(page, name):
    try:
        page.screenshot(path=os.path.join(BASE, "shots", name))
        log(f"SHOT:{name}")
    except Exception:
        pass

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
        time.sleep(3)
        log("MARKER=" + str(page.evaluate("() => document.documentElement.getAttribute('data-qcsu')")))

        btn.click(timeout=10000)
        time.sleep(3)

        # 一次塞2个文件（等价用户多选）-> 触发 change -> 插件应拦截并串行
        with page.expect_file_chooser(timeout=15000) as fc:
            page.get_by_text("点击上传").first.click()
        fc.value.set_files([F1, F2])
        log("TWO_FILES_SET")

        # 插件面板应出现（接管或检测到上传框）
        try:
            page.locator("#qcsu-panel").wait_for(state="attached", timeout=20000)
            log("PANEL_APPEARED")
        except Exception:
            log("PANEL_NOT_APPEARED")

        # 观察插件日志 90 秒（用 Playwright 遍历所有 frame 读探针，跨域也能读）
        seen = set()
        for i in range(30):
            time.sleep(3)
            snap = {"frames": []}
            for fr in page.frames:
                try:
                    info = fr.evaluate("""() => {
                      const d = document.documentElement;
                      return {
                        seen: d.getAttribute('data-qcsu-seen'),
                        intercept: d.getAttribute('data-qcsu-intercept'),
                        last: d.getAttribute('data-qcsu-last'),
                        queue: d.getAttribute('data-qcsu-queue'),
                        panel: !!document.getElementById('qcsu-panel'),
                        hasDrawer: !!document.querySelector('.oc-drawer'),
                        rows: Array.from(document.querySelectorAll('.oc-drawer tr, .oc-drawer [class*=table__row]'))
                          .map(r => (r.innerText||'').replace(/\\s+/g,' ').slice(0,80))
                          .filter(t => t && !t.startsWith('文件名称'))
                      };
                    }""")
                    if info["seen"] or info["panel"] or info["hasDrawer"] or info["rows"]:
                        info["url"] = fr.url[:90]
                        snap["frames"].append(info)
                except Exception:
                    continue
            key = json.dumps(snap, ensure_ascii=False)
            if key not in seen:
                seen.add(key)
                log(f"T{i*3}s " + json.dumps(snap, ensure_ascii=False))
            if i in (5, 15, 28):
                shot(page, f"k{i}_panel.png")

        shot(page, "k_final.png")
        log("E2E_DONE")
    except Exception:
        log("ERR " + traceback.format_exc())
        shot(page, "k_error.png")
    time.sleep(30)
    ctx.close()
