# -*- coding: utf-8 -*-
"""保持浏览器打开等待扫码，登录成功后自动探索视频库上传页面"""
import sys, time, os, json, io
from playwright.sync_api import sync_playwright

URL = "https://qianchuan.jinritemai.com/tools/creative-management/video-library"
BASE = os.path.dirname(os.path.abspath(__file__))
USER_DATA = os.path.join(BASE, "browser_profile")
SHOT_DIR = os.path.join(BASE, "shots")
os.makedirs(SHOT_DIR, exist_ok=True)

def log(msg):
    print(msg, flush=True)

def shot(page, name):
    path = os.path.join(SHOT_DIR, name)
    page.screenshot(path=path)
    log(f"SHOT:{path}")
    return path

def dump_dom(page, name):
    path = os.path.join(BASE, name)
    html = page.content()
    with open(path, "w", encoding="utf-8") as f:
        f.write(html)
    log(f"DOM:{path}")

def file_inputs_info(page):
    return page.evaluate("""() => {
      return Array.from(document.querySelectorAll('input[type=file]')).map(el => ({
        accept: el.accept, multiple: el.multiple, name: el.name, id: el.id,
        cls: String(el.className).slice(0,120),
        parentCls: String(el.parentElement ? el.parentElement.className : '').slice(0,160),
        visible: el.getBoundingClientRect().width > 0
      }));
    }""")

with sync_playwright() as p:
    ctx = p.chromium.launch_persistent_context(
        USER_DATA, headless=False, viewport={"width": 1500, "height": 950},
        args=["--disable-blink-features=AutomationControlled"])
    page = ctx.pages[0] if ctx.pages else ctx.new_page()
    page.goto(URL, wait_until="domcontentloaded", timeout=60000)
    time.sleep(6)

    # ---- 阶段1：等扫码（最长10分钟）----
    logged = False
    for i in range(120):
        cur = page.url
        if "login" not in cur and "passport" not in cur:
            logged = True
            log(f"LOGIN_OK url={cur}")
            break
        if i % 9 == 0:  # 每45秒刷新一次二维码截图
            try:
                page.screenshot(path=os.path.join(SHOT_DIR, "qr.png"))
                log(f"SHOT:{os.path.join(SHOT_DIR,'qr.png')}")
            except Exception as e:
                log("shot err " + str(e))
        time.sleep(5)

    if not logged:
        log("TIMEOUT_NO_LOGIN")
        ctx.close()
        sys.exit(0)

    # ---- 阶段2：登录成功，探索视频库页面 ----
    time.sleep(8)
    shot(page, "s2_video_library.png")
    dump_dom(page, "s2_video_library.html")
    log("FILE_INPUTS=" + json.dumps(file_inputs_info(page), ensure_ascii=False))

    # 找"上传"入口按钮
    candidates = page.evaluate("""() => {
      const out = [];
      const els = document.querySelectorAll('button, [role=button], a, span, div');
      for (const el of els) {
        const t = (el.textContent || '').trim();
        if (t.length > 0 && t.length <= 12 && /上传|新建|添加视频|upload/i.test(t)) {
          const r = el.getBoundingClientRect();
          if (r.width > 0 && r.height > 0) {
            out.push({tag: el.tagName, text: t.slice(0,30), cls: String(el.className).slice(0,150),
                      x: Math.round(r.x), y: Math.round(r.y), w: Math.round(r.width), h: Math.round(r.height)});
          }
        }
      }
      return out.slice(0, 40);
    }""")
    log("UPLOAD_CANDIDATES=" + json.dumps(candidates, ensure_ascii=False, indent=1))

    # 点击最像"上传视频"的按钮
    clicked = False
    for c in candidates:
        if re_upload := True:
            pass
    for c in candidates:
        if c["tag"] == "BUTTON" or "btn" in c["cls"]:
            try:
                page.mouse.click(c["x"] + c["w"] / 2, c["y"] + c["h"] / 2)
                clicked = True
                log(f"CLICKED {c}")
                break
            except Exception as e:
                log("click err " + str(e))
    if not clicked and candidates:
        c = candidates[0]
        page.mouse.click(c["x"] + c["w"] / 2, c["y"] + c["h"] / 2)
        clicked = True
        log(f"CLICKED_FALLBACK {c}")

    if clicked:
        time.sleep(5)
        shot(page, "s3_after_click.png")
        dump_dom(page, "s3_after_click.html")
        log("FILE_INPUTS2=" + json.dumps(file_inputs_info(page), ensure_ascii=False))

    log("EXPLORE_DONE_BROWSER_STILL_OPEN")
    # 保持浏览器打开 30 分钟供后续操作
    for i in range(360):
        time.sleep(5)
    ctx.close()
