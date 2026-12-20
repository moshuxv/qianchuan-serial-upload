# -*- coding: utf-8 -*-
"""通用清理：把视频库里所有 ok_test*/ok_big* 测试视频删干净（循环直到没有）"""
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

def poll(page):
    return page.evaluate("""() => Array.from(document.querySelectorAll('tr'))
        .map(r => (r.innerText||'').replace(/\\s+/g,' ').slice(0,80))
        .filter(t => /ok_test|ok_big/.test(t))""")

with sync_playwright() as p:
    ctx = p.chromium.launch_persistent_context(USER_DATA, headless=False,
                                              viewport={"width": 1500, "height": 950})
    page = ctx.pages[0] if ctx.pages else ctx.new_page()
    page.goto(URL, wait_until="commit", timeout=120000)
    page.locator("button:has-text('上传视频')").first.wait_for(state="visible", timeout=90000)
    time.sleep(8)

    for round_i in range(12):
        rows = poll(page)
        if not rows:
            log(f"ROUND{round_i} CLEAN")
            break
        name = None
        for r in rows:
            m = r.strip().split(" ")[0]
            name = m
            break
        log(f"ROUND{round_i} target={name} total={len(rows)}")
        try:
            loc = page.locator(f"tr:has-text('{name}')").first
            loc.hover(timeout=4000)
            time.sleep(0.6)
            loc.get_by_text("删除", exact=True).first.click(timeout=6000)
            log(f"CLICK_DEL {name}")
        except Exception as e:
            log(f"DEL_ERR {name} {e!r}")
            shot(page, f"clean_err_{round_i}.png")
            time.sleep(2)
            continue
        time.sleep(2)
        clicked = False
        for text in ["确认", "确定", "确认删除"]:
            try:
                btn = page.get_by_role("button", name=text).last
                if btn.count() and btn.is_visible():
                    btn.click(timeout=4000)
                    log(f"CONFIRM {text}")
                    clicked = True
                    break
            except Exception:
                continue
        if not clicked:
            log("NO_CONFIRM_BTN")
            shot(page, f"clean_nobtn_{round_i}.png")
        time.sleep(4)
        try:
            page.reload(wait_until="domcontentloaded", timeout=60000)
            page.locator("button:has-text('上传视频')").first.wait_for(state="visible", timeout=60000)
            time.sleep(5)
        except Exception:
            pass

    log("FINAL=" + json.dumps(poll(page), ensure_ascii=False))
    shot(page, "clean_final.png")
    time.sleep(3)
    ctx.close()
