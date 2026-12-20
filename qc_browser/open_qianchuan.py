# -*- coding: utf-8 -*-
"""打开千川后台，截图二维码供用户扫码登录"""
import sys, time, os
from playwright.sync_api import sync_playwright

URL = "https://qianchuan.jinritemai.com/tools/creative-management/video-library"
USER_DATA = os.path.join(os.path.dirname(os.path.abspath(__file__)), "browser_profile")
SHOT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "shots")
os.makedirs(SHOT_DIR, exist_ok=True)

def shot(page, name):
    path = os.path.join(SHOT_DIR, name)
    page.screenshot(path=path, full_page=False)
    print(f"SHOT:{path}")

with sync_playwright() as p:
    ctx = p.chromium.launch_persistent_context(
        USER_DATA, headless=False, viewport={"width": 1440, "height": 900},
        args=["--disable-blink-features=AutomationControlled"])
    page = ctx.pages[0] if ctx.pages else ctx.new_page()
    page.goto(URL, wait_until="domcontentloaded", timeout=60000)
    for i in range(10):
        time.sleep(3)
        cur = page.url
        title = page.title()
        print(f"[{i}] url={cur} title={title}")
        if "video-library" in cur and "passport" not in cur and "login" not in cur.lower():
            # 可能已登录或页面已加载
            shot(page, "page_0.png")
        else:
            shot(page, f"page_{i}.png")
    ctx.close()
