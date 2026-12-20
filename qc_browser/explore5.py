# -*- coding: utf-8 -*-
"""探索5：打开上传弹窗 -> 拦截文件选择器拿 input 属性 -> dump 弹窗 DOM"""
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
        page.screenshot(path=os.path.join(SHOT_DIR, name))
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
        shot(page, "f1_library.png")

        # 点"上传视频"主按钮
        btn = page.locator("button:has-text('上传视频')").first
        btn.click(timeout=10000)
        time.sleep(4)
        shot(page, "f2_dialog.png")

        # 点"点击上传"并拦截 file chooser
        fc_info = None
        try:
            with page.expect_file_chooser(timeout=15000) as fc:
                page.get_by_text("点击上传").first.click()
            chooser = fc.value
            log("FILE_CHOOSER multiple=" + str(chooser.is_multiple()))
            el = chooser.element
            info = el.evaluate("""el => ({
                accept: el.accept, multiple: el.multiple, id: el.id, name: el.name,
                cls: String(el.className),
                parentCls: String(el.parentElement ? el.parentElement.className : ''),
                parentChain: (() => { let c=[],n=el; for(let i=0;i<6&&n;i++){c.push(n.tagName+'.'+String(n.className).slice(0,80)); n=n.parentElement;} return c; })()
            })""")
            log("INPUT_ATTRS=" + json.dumps(info, ensure_ascii=False, indent=1))
        except Exception as e:
            log("FILE_CHOOSER_ERR " + repr(e))

        # 关掉可能弹出的系统文件框（Esc）
        page.keyboard.press("Escape")
        time.sleep(2)

        # dump 弹窗 DOM：找 class 含 modal/dialog 的最外层
        html = page.content()
        with open(os.path.join(BASE, "f3_full.html"), "w", encoding="utf-8") as f:
            f.write(html)
        log(f"DOM:f3_full.html len={len(html)}")

        # 提取弹窗区域 HTML
        dlg = page.evaluate("""() => {
          const cands = document.querySelectorAll('[class*="modal"], [class*="dialog"], [class*="Modal"], [class*="Dialog"]');
          let best = null, bestLen = 0;
          for (const el of cands) {
            const t = el.textContent || '';
            if (t.includes('上传') && t.length > bestLen && t.length < 20000) { best = el; bestLen = t.length; }
          }
          return best ? best.outerHTML : '';
        }""")
        if dlg:
            with open(os.path.join(BASE, "f3_dialog.html"), "w", encoding="utf-8") as f:
                f.write(dlg)
            log(f"DOM:f3_dialog.html len={len(dlg)}")
        else:
            log("NO_DIALOG_EXTRACTED")
        shot(page, "f3_final.png")
        log("EXPLORE5_DONE")
    except Exception:
        log("ERR " + traceback.format_exc())
        shot(page, "f_error.png")
    time.sleep(300)
    ctx.close()
