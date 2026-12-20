# -*- coding: utf-8 -*-
"""探索6：假视频走真实上传流程，观察列表行状态文案（预期失败，不污染素材库）"""
import os, json, time, traceback
from playwright.sync_api import sync_playwright

URL = ("https://qianchuan.jinritemai.com/tools/creative-management/video-library"
       "?aavid=1878397020984457&x_tt_random=1794387224240")
BASE = os.path.dirname(os.path.abspath(__file__))
USER_DATA = os.path.join(BASE, "browser_profile")
SHOT_DIR = os.path.join(SHOT_DIR_BASE := os.path.join(BASE, "shots"), "")
DUMMY = os.path.join(BASE, "test_video.mp4")

def log(m): print(m, flush=True)

def shot(page, name):
    try:
        page.screenshot(path=os.path.join(BASE, "shots", name))
        log(f"SHOT:{name}")
    except Exception as e:
        log(f"shot_err {name}: {e}")

with sync_playwright() as p:
    ctx = p.chromium.launch_persistent_context(
        USER_DATA, headless=False, viewport={"width": 1500, "height": 950},
        args=["--disable-blink-features=AutomationControlled"])
    page = ctx.pages[0] if ctx.pages else ctx.new_page()
    try:
        page.goto(URL, wait_until="domcontentloaded", timeout=60000)
        time.sleep(10)
        page.locator("button:has-text('上传视频')").first.click(timeout=10000)
        time.sleep(3)

        # 拦截文件选择器，塞入假文件（等价于用户选中文件）
        with page.expect_file_chooser(timeout=15000) as fc:
            page.get_by_text("点击上传").first.click()
        chooser = fc.value
        chooser.set_files(DUMMY)
        log("DUMMY_FILE_SET")

        # 轮询观察 45 秒：抽屉里的行状态
        for i in range(15):
            time.sleep(3)
            state = page.evaluate("""() => {
              const drawer = document.querySelector('.oc-drawer') || document.querySelector('[class*="drawer"]');
              if (!drawer) return {drawer: false};
              const rows = Array.from(drawer.querySelectorAll('tr, [class*="table-row"], [class*="table__row"]'))
                .map(r => (r.innerText || '').replace(/\\s+/g, ' ').trim().slice(0, 120))
                .filter(t => t && t !== '文件名称 标签 操作');
              const count = (drawer.querySelector('.oc-create-material-submit-bar-count') || {}).textContent || '';
              const btns = Array.from(drawer.querySelectorAll('button')).map(b => ({
                text: (b.textContent || '').trim(), disabled: b.disabled || b.className.includes('disabled')
              })).filter(b => ['确定','取消'].includes(b.text));
              const progress = Array.from(drawer.querySelectorAll('[class*="progress"]')).map(el => ({
                cls: String(el.className).slice(0,100), text: (el.textContent||'').trim().slice(0,40)
              }));
              return {drawer: true, rows, count: count.trim(), btns, progress};
            }""")
            log(f"T{i*3}s " + json.dumps(state, ensure_ascii=False))
            if i in (2, 6, 10, 14):
                shot(page, f"g{i}_state.png")

        # 点取消关闭抽屉
        try:
            page.locator(".oc-drawer button:has-text('取消')").first.click(timeout=5000)
            log("CLICKED_CANCEL")
        except Exception as e:
            log("cancel_err " + repr(e))
            page.keyboard.press("Escape")
        time.sleep(3)
        shot(page, "g_final.png")
        log("EXPLORE6_DONE")
    except Exception:
        log("ERR " + traceback.format_exc())
        shot(page, "g_error.png")
    time.sleep(120)
    ctx.close()
