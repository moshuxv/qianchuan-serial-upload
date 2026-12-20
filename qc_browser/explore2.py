# -*- coding: utf-8 -*-
"""已登录，直接探索千川视频库上传页面"""
import os, json, time
from playwright.sync_api import sync_playwright

URL = "https://qianchuan.jinritemai.com/tools/creative-management/video-library"
BASE = os.path.dirname(os.path.abspath(__file__))
USER_DATA = os.path.join(BASE, "browser_profile")
SHOT_DIR = os.path.join(BASE, "shots")
os.makedirs(SHOT_DIR, exist_ok=True)

def log(m): print(m, flush=True)

def shot(page, name):
    path = os.path.join(SHOT_DIR, name)
    page.screenshot(path=path)
    log(f"SHOT:{path}")

def dump_dom(page, name):
    path = os.path.join(BASE, name)
    with open(path, "w", encoding="utf-8") as f:
        f.write(page.content())
    log(f"DOM:{path}")

def file_inputs_info(page):
    return page.evaluate("""() => Array.from(document.querySelectorAll('input[type=file]')).map(el => ({
        accept: el.accept, multiple: el.multiple, id: el.id,
        cls: String(el.className).slice(0,150),
        parentCls: String(el.parentElement ? el.parentElement.className : '').slice(0,200),
        visible: el.getBoundingClientRect().width > 0
    }))""")

def find_upload_entries(page):
    return page.evaluate("""() => {
      const out = [];
      for (const el of document.querySelectorAll('button, [role=button], a, span, div')) {
        const t = (el.textContent || '').trim();
        if (t && t.length <= 14 && /^(上传|上传视频|新建|添加视频|上传素材|视频上传)/.test(t)) {
          const r = el.getBoundingClientRect();
          if (r.width > 0 && r.height > 0 && r.y > 0 && r.y < 900) {
            out.push({tag: el.tagName, text: t.slice(0,30), cls: String(el.className).slice(0,180),
                      x: Math.round(r.x), y: Math.round(r.y), w: Math.round(r.width), h: Math.round(r.height)});
          }
        }
      }
      return out.slice(0, 50);
    }""")

with sync_playwright() as p:
    ctx = p.chromium.launch_persistent_context(
        USER_DATA, headless=False, viewport={"width": 1500, "height": 950},
        args=["--disable-blink-features=AutomationControlled"])
    page = ctx.pages[0] if ctx.pages else ctx.new_page()
    page.goto(URL, wait_until="domcontentloaded", timeout=60000)
    time.sleep(10)
    log("URL_NOW=" + page.url)
    shot(page, "e1_video_library.png")
    log("FILE_INPUTS=" + json.dumps(file_inputs_info(page), ensure_ascii=False))
    cands = find_upload_entries(page)
    log("ENTRIES=" + json.dumps(cands, ensure_ascii=False, indent=1))
    dump_dom(page, "e1_video_library.html")

    # 点第一个含"上传"的可点击元素
    target = None
    for c in cands:
        if c["tag"] in ("BUTTON", "A") or "btn" in c["cls"].lower():
            target = c; break
    if not target and cands:
        target = cands[0]
    if target:
        log("CLICKING=" + json.dumps(target, ensure_ascii=False))
        page.mouse.click(target["x"] + target["w"] / 2, target["y"] + target["h"] / 2)
        time.sleep(6)
        shot(page, "e2_after_upload_click.png")
        log("FILE_INPUTS2=" + json.dumps(file_inputs_info(page), ensure_ascii=False))
        dump_dom(page, "e2_after_upload_click.html")
    else:
        log("NO_ENTRY_FOUND")

    log("EXPLORE2_DONE")
    time.sleep(120)  # 保持打开供后续操作
    ctx.close()
