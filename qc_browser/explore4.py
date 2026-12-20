# -*- coding: utf-8 -*-
"""探索4：处理账户选择页 -> 进入账户 -> 等视频库加载 -> 找上传入口"""
import os, json, time, traceback
from playwright.sync_api import sync_playwright

URL = ("https://qianchuan.jinritemai.com/tools/creative-management/video-library"
       "?aavid=1878397020984457&x_tt_random=1794387224240")
BASE = os.path.dirname(os.path.abspath(__file__))
USER_DATA = os.path.join(BASE, "browser_profile")
SHOT_DIR = os.path.join(BASE, "shots")
os.makedirs(SHOT_DIR, exist_ok=True)

def log(m): print(m, flush=True)

def shot(page, name):
    try:
        path = os.path.join(SHOT_DIR, name)
        page.screenshot(path=path)
        log(f"SHOT:{path}")
    except Exception as e:
        log(f"shot_err {name}: {e}")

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
        for i in r["inputs"]: i["frame"] = fr.url[:100]
        for e in r["entries"]: e["frame"] = fr.url[:100]
        inputs += r["inputs"]
        entries += r["entries"]
    return inputs, entries

def dump_frames(page, tag):
    for idx, fr in enumerate(page.frames):
        if fr == page.main_frame:
            continue
        try:
            html = fr.content()
            if len(html) > 2000:
                with open(os.path.join(BASE, f"{tag}_frame_{idx}.html"), "w", encoding="utf-8") as f:
                    f.write(f"<!-- frame_url: {fr.url} -->\n" + html)
                log(f"DOM:{tag}_frame_{idx} url={fr.url[:120]} len={len(html)}")
        except Exception:
            pass

with sync_playwright() as p:
    ctx = p.chromium.launch_persistent_context(
        USER_DATA, headless=False, viewport={"width": 1500, "height": 950},
        args=["--disable-blink-features=AutomationControlled"])
    page = ctx.pages[0] if ctx.pages else ctx.new_page()

    stage = "goto"
    entered_account = False
    try:
        page.goto(URL, wait_until="domcontentloaded", timeout=60000)
        for i in range(50):
            time.sleep(3)
            cur = page.url
            inputs, entries = scan_frames(page)

            # 阶段A：落在账户选择页 -> 找到目标账户点进去
            if "account-manage" in cur and not entered_account:
                if i % 3 == 0:
                    shot(page, f"a{i}_account_page.png")
                clicked = page.evaluate("""() => {
                  const want = ['1878397020984457'];
                  const els = document.querySelectorAll('button, [role=button], a, div[class*=card], div[class*=item], span');
                  for (const el of els) {
                    const t = (el.textContent || '').trim();
                    if (!t || t.length > 60) continue;
                    if (/进入|投放管理|去投放|查看/.test(t) && el.getBoundingClientRect().width > 0) {
                      const r = el.getBoundingClientRect();
                      return {text: t.slice(0,40), x: Math.round(r.x + r.width/2), y: Math.round(r.y + r.height/2)};
                    }
                  }
                  return null;
                }""")
                if clicked:
                    log(f"ACCOUNT_CLICK {clicked}")
                    page.mouse.click(clicked["x"], clicked["y"])
                    time.sleep(5)
                else:
                    # 打印账户页可见文案帮助诊断
                    texts = page.evaluate("""() => Array.from(document.querySelectorAll('*'))
                      .filter(el => el.childElementCount===0 && el.textContent.trim().length>0)
                      .slice(0,80).map(el => el.textContent.trim().slice(0,40))""")
                    log("ACCOUNT_TEXTS=" + json.dumps(texts, ensure_ascii=False))
                continue

            # 阶段B：视频库加载完成判定
            if inputs or entries:
                log(f"FOUND at {i*3}s url={cur[:120]}")
                break

        log("FRAMES=" + json.dumps([f.url[:120] for f in page.frames], ensure_ascii=False))
        log("FILE_INPUTS=" + json.dumps(inputs, ensure_ascii=False))
        log("ENTRIES=" + json.dumps(entries[:30], ensure_ascii=False, indent=1))
        shot(page, "e5_library.png")
        dump_frames(page, "e5")

        if entries:
            target = None
            for c in entries:
                if c["tag"] in ("BUTTON", "A") or "btn" in c["cls"].lower() or c["text"] in ("上传视频", "上传"):
                    target = c; break
            if not target:
                target = entries[0]
            log("CLICKING=" + json.dumps(target, ensure_ascii=False))
            page.mouse.click(target["x"] + target["w"] / 2, target["y"] + target["h"] / 2)
            time.sleep(8)
            shot(page, "e6_after_click.png")
            inputs2, entries2 = scan_frames(page)
            log("FILE_INPUTS2=" + json.dumps(inputs2, ensure_ascii=False))
            dump_frames(page, "e6")

        log("EXPLORE4_DONE")
    except Exception:
        log("ERR " + traceback.format_exc())
        shot(page, "e5_error.png")

    time.sleep(600)
    ctx.close()
