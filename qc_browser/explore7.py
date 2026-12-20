# -*- coding: utf-8 -*-
"""探索7：真实小视频完整上传，观察 上传中/成功 状态文案与确定按钮状态，最后取消"""
import os, json, time, traceback
from playwright.sync_api import sync_playwright

URL = ("https://qianchuan.jinritemai.com/tools/creative-management/video-library"
       "?aavid=1878397020984457&x_tt_random=1794387224240")
BASE = os.path.dirname(os.path.abspath(__file__))
USER_DATA = os.path.join(BASE, "browser_profile")
VIDEO = os.path.join(BASE, "real_test2.mp4")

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
        btn = page.locator("button:has-text('上传视频')").first
        btn.wait_for(state="visible", timeout=90000)
        btn.click(timeout=10000)
        time.sleep(3)

        with page.expect_file_chooser(timeout=15000) as fc:
            page.get_by_text("点击上传").first.click()
        fc.value.set_files(VIDEO)
        log("REAL_FILE_SET")

        # 高频轮询 60 秒，抓上传中与成功状态
        seen = set()
        for i in range(30):
            time.sleep(2)
            state = page.evaluate("""() => {
              const drawer = document.querySelector('.oc-drawer');
              if (!drawer) return {drawer: false};
              const rows = Array.from(drawer.querySelectorAll('tr, [class*="table__row"], [class*="table-row"]'))
                .map(r => (r.innerText || '').replace(/\\s+/g, ' ').trim().slice(0, 150))
                .filter(t => t && !t.startsWith('文件名称'));
              const count = (drawer.querySelector('.oc-create-material-submit-bar-count') || {}).textContent || '';
              const btns = Array.from(drawer.querySelectorAll('button')).map(b => ({
                text: (b.textContent || '').trim(),
                disabled: !!b.disabled || String(b.className).includes('disabled'),
                cls: String(b.className).slice(0,120)
              })).filter(b => ['确定','取消'].includes(b.text));
              const statusEls = Array.from(drawer.querySelectorAll('[class*="status"], [class*="state"], [class*="progress"], [class*="percent"]'))
                .map(el => ({cls: String(el.className).slice(0,120), text: (el.textContent||'').trim().slice(0,60)}))
                .filter(e => e.text);
              return {drawer: true, rows, count: count.trim(), btns, statusEls};
            }""")
            key = json.dumps(state, ensure_ascii=False, sort_keys=True)
            if key not in seen:
                seen.add(key)
                log(f"T{i*2}s " + json.dumps(state, ensure_ascii=False))
                if i in (1, 3, 7, 12, 20, 29):
                    shot(page, f"h{i}_state.png")
            # 成功判定：行内出现"上传成功"或 count 变为 1/100 且无上传中
            if any("上传成功" in r for r in state.get("rows", [])) or state.get("count","").startswith("已选择1/100"):
                log("SUCCESS_STATE_REACHED")
                shot(page, "h_success.png")
                break

        # 点取消（用 JS 直接点，避免遮挡问题）
        canceled = page.evaluate("""() => {
          const drawer = document.querySelector('.oc-drawer');
          if (!drawer) return 'no_drawer';
          for (const b of drawer.querySelectorAll('button')) {
            if ((b.textContent || '').trim() === '取消') { b.click(); return 'clicked'; }
          }
          return 'no_btn';
        }""")
        log("CANCEL=" + str(canceled))
        time.sleep(3)
        shot(page, "h_after_cancel.png")
        log("EXPLORE7_DONE")
    except Exception:
        log("ERR " + traceback.format_exc())
        shot(page, "h_error.png")
    time.sleep(60)
    ctx.close()
