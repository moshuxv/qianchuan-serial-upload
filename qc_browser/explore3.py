# -*- coding: utf-8 -*-
"""探索千川视频库：遍历 iframe 轮询等加载，找上传入口并点击"""
import os, json, time
from playwright.sync_api import sync_playwright

URL = ("https://qianchuan.jinritemai.com/tools/creative-management/video-library"
       "?aavid=1878397020984457&x_tt_random=1794387224240")
BASE = os.path.dirname(os.path.abspath(__file__))
USER_DATA = os.path.join(BASE, "browser_profile")
SHOT_DIR = os.path.join(BASE, "shots")
os.makedirs(SHOT_DIR, exist_ok=True)

def log(m): print(m, flush=True)

def shot(page, name):
    path = os.path.join(SHOT_DIR, name)
    page.screenshot(path=path)
    log(f"SHOT:{path}")

JS_SCAN = """() => {
  const res = {inputs: [], entries: []};
  for (const el of document.querySelectorAll('input[type=file]')) {
    const r = el.getBoundingClientRect();
    res.inputs.push({accept: el.accept, multiple: el.multiple, id: el.id,
      cls: String(el.className).slice(0,150),
      parentCls: String(el.parentElement ? el.parentElement.className : '').slice(0,200),
      visible: r.width > 0});
  }
  for (const el of document.querySelectorAll('button, [role=button], a, span, div')) {
    const t = (el.textContent || '').trim();
    if (t && t.length <= 14 && /^(上传|上传视频|上传素材|添加视频|新建视频|本地上传)/.test(t)) {
      const r = el.getBoundingClientRect();
      if (r.width > 0 && r.height > 0 && r.y > 0 && r.y < 950) {
        res.entries.push({tag: el.tagName, text: t.slice(0,30), cls: String(el.className).slice(0,180),
          x: Math.round(r.x), y: Math.round(r.y), w: Math.round(r.width), h: Math.round(r.height)});
      }
    }
  }
  return res;
}"""

def scan_frames(page):
    inputs, entries = [], []
    for fr in page.frames:
        try:
            r = fr.evaluate(JS_SCAN)
        except Exception:
            continue
        for i in r["inputs"]:
            i["frame"] = fr.url[:100]
        for e in r["entries"]:
            e["frame"] = fr.url[:100]
        inputs += r["inputs"]
        entries += r["entries"]
    return inputs, entries

with sync_playwright() as p:
    ctx = p.chromium.launch_persistent_context(
        USER_DATA, headless=False, viewport={"width": 1500, "height": 950},
        args=["--disable-blink-features=AutomationControlled"])
    page = ctx.pages[0] if ctx.pages else ctx.new_page()
    page.goto(URL, wait_until="domcontentloaded", timeout=60000)

    # 轮询等待加载，最长90秒
    inputs, entries = [], []
    for i in range(30):
        time.sleep(3)
        inputs, entries = scan_frames(page)
        if inputs or entries:
            log(f"FOUND at {i*3}s")
            break
    log("FRAMES=" + json.dumps([f.url[:120] for f in page.frames], ensure_ascii=False))
    log("FILE_INPUTS=" + json.dumps(inputs, ensure_ascii=False))
    log("ENTRIES=" + json.dumps(entries[:30], ensure_ascii=False, indent=1))
    shot(page, "e3_video_library.png")

    # 保存匹配 frame 的 HTML
    for idx, fr in enumerate(page.frames):
        if fr == page.main_frame:
            continue
        try:
            html = fr.content()
            if len(html) > 2000:
                with open(os.path.join(BASE, f"e3_frame_{idx}.html"), "w", encoding="utf-8") as f:
                    f.write(f"<!-- frame_url: {fr.url} -->\n" + html)
                log(f"DOM:frame_{idx} url={fr.url[:120]} len={len(html)}")
        except Exception as e:
            log(f"frame {idx} err {e}")

    # 点击上传入口
    if entries:
        target = None
        for c in entries:
            if c["tag"] in ("BUTTON", "A") or "btn" in c["cls"].lower() or c["text"] in ("上传视频", "上传"):
                target = c; break
        if not target:
            target = entries[0]
        log("CLICKING=" + json.dumps(target, ensure_ascii=False))
        # 找到该 entry 所在 frame，用 frame 内坐标点击（相对视口即可，主页面坐标一致）
        page.mouse.click(target["x"] + target["w"] / 2, target["y"] + target["h"] / 2)
        time.sleep(8)
        shot(page, "e4_after_click.png")
        inputs2, entries2 = scan_frames(page)
        log("FILE_INPUTS2=" + json.dumps(inputs2, ensure_ascii=False))
        for idx, fr in enumerate(page.frames):
            if fr == page.main_frame:
                continue
            try:
                html = fr.content()
                if len(html) > 2000:
                    with open(os.path.join(BASE, f"e4_frame_{idx}.html"), "w", encoding="utf-8") as f:
                        f.write(f"<!-- frame_url: {fr.url} -->\n" + html)
                    log(f"DOM4:frame_{idx} url={fr.url[:120]} len={len(html)}")
            except Exception as e:
                log(f"frame {idx} err {e}")
    else:
        log("NO_ENTRY_FOUND")

    log("EXPLORE3_DONE")
    time.sleep(600)
    ctx.close()
