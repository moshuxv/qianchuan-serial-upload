# -*- coding: utf-8 -*-
"""逐行删除测试视频：点行内删除 -> 弹窗确认"""
import os, json, time
from playwright.sync_api import sync_playwright

URL = ("https://qianchuan.jinritemai.com/tools/creative-management/video-library"
       "?aavid=1878397020984457&x_tt_random=1794387224240")
BASE = os.path.dirname(os.path.abspath(__file__))
USER_DATA = os.path.join(BASE, "browser_profile")

def log(m): print(m, flush=True)
def shot(page, n):
    try:
        page.screenshot(path=os.path.join(BASE, "shots", n)); log(f"SHOT:{n}")
    except Exception: pass

with sync_playwright() as p:
    ctx = p.chromium.launch_persistent_context(USER_DATA, headless=False,
                                              viewport={"width": 1500, "height": 950})
    page = ctx.pages[0] if ctx.pages else ctx.new_page()
    page.goto(URL, wait_until="commit", timeout=120000)
    page.locator("button:has-text('上传视频')").first.wait_for(state="visible", timeout=90000)
    time.sleep(8)

    for name in ["ok_test2.mp4", "ok_test.mp4"]:
        loc = page.locator(f"tr:has-text('{name}')").first
        if loc.count() == 0:
            log(f"NOT_FOUND {name}")
            continue
        try:
            loc.get_by_text("删除", exact=True).first.click(timeout=5000)
            log(f"CLICK_DEL_ROWLINK {name}")
        except Exception as e:
            log(f"ROW_DEL_ERR {name} {e!r}")
            continue
        time.sleep(2)
        shot(page, f"s_dialog_{name}.png")

        # 弹窗里的确认按钮
        try:
            modal_btns = page.evaluate("""() => Array.from(document.querySelectorAll('button'))
              .filter(b => b.getBoundingClientRect().width > 0)
              .map(b => ({t:(b.textContent||'').trim(), cls:String(b.className).slice(0,80)}))
              .filter(b => b.t && b.t.length < 8)""")
            log("VISIBLE_BTNS=" + json.dumps(modal_btns, ensure_ascii=False))
        except Exception as e:
            log("btn_dump_err " + repr(e))

        for text in ["确认", "确定", "确认删除"]:
            try:
                btn = page.get_by_role("button", name=text).last
                if btn.count() and btn.is_visible():
                    btn.click(timeout=4000)
                    log(f"CONFIRM_CLICKED {text}")
                    break
            except Exception:
                continue
        time.sleep(4)
        shot(page, f"s_after_{name}.png")

    remaining = page.evaluate("""() => Array.from(document.querySelectorAll('tr'))
        .map(r => (r.innerText||'').replace(/\\s+/g,' ').slice(0,60))
        .filter(t => /ok_test/.test(t))""")
    log("REMAINING=" + json.dumps(remaining, ensure_ascii=False))
    shot(page, "s_final.png")
    time.sleep(3)
    ctx.close()
