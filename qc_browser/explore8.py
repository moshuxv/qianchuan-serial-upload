# -*- coding: utf-8 -*-
"""探索8：抓上传接口响应，看服务端真实拒绝原因；遍历iframe扫描抽屉"""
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

JS_SCAN = """() => {
  const drawer = document.querySelector('.oc-drawer') || document.querySelector('[class*="oc-drawer"]');
  if (!drawer) return {drawer: false};
  const rows = Array.from(drawer.querySelectorAll('tr, [class*="table__row"], [class*="table-row"]'))
    .map(r => (r.innerText || '').replace(/\\s+/g, ' ').trim().slice(0, 160))
    .filter(t => t && !t.startsWith('文件名称'));
  const count = (drawer.querySelector('.oc-create-material-submit-bar-count') || {}).textContent || '';
  const btns = Array.from(drawer.querySelectorAll('button')).map(b => ({
    text: (b.textContent || '').trim(),
    disabled: !!b.disabled || String(b.className).includes('disabled')
  })).filter(b => ['确定','取消'].includes(b.text));
  return {drawer: true, rows, count: count.trim(), btns};
}"""

def scan_frames(page):
    for fr in page.frames:
        try:
            r = fr.evaluate(JS_SCAN)
            if r and r.get("drawer"):
                r["frame"] = fr.url[:80]
                return r
        except Exception:
            continue
    return {"drawer": False}

with sync_playwright() as p:
    ctx = p.chromium.launch_persistent_context(
        USER_DATA, headless=False, viewport={"width": 1500, "height": 950},
        args=["--disable-blink-features=AutomationControlled"])
    page = ctx.pages[0] if ctx.pages else ctx.new_page()

    # 监听上传相关响应
    captured = []
    def on_response(resp):
        try:
            u = resp.url
            if any(k in u for k in ("upload", "material", "/file/", "video")) and resp.request.method in ("POST", "PUT"):
                body = ""
                try:
                    body = resp.text()[:1500]
                except Exception:
                    body = "<no body>"
                captured.append({"url": u[:200], "status": resp.status, "body": body})
                log(f"RESP {resp.status} {u[:150]}")
                log(f"BODY {body[:600]}")
        except Exception:
            pass
    page.on("response", on_response)

    try:
        page.goto(URL, wait_until="domcontentloaded", timeout=60000)
        btn = page.locator("button:has-text('上传视频')").first
        btn.wait_for(state="visible", timeout=90000)
        btn.click(timeout=10000)
        time.sleep(3)

        with page.expect_file_chooser(timeout=15000) as fc:
            page.get_by_text("点击上传").first.click()
        fc.value.set_files(VIDEO)
        log("FILE_SET real_test2.mp4")

        seen = set()
        for i in range(40):
            time.sleep(2)
            st = scan_frames(page)
            key = json.dumps(st, ensure_ascii=False, sort_keys=True)
            if key not in seen:
                seen.add(key)
                log(f"T{i*2}s " + json.dumps(st, ensure_ascii=False))
                if i in (2, 8, 16):
                    shot(page, f"i{i}_state.png")
            rows = st.get("rows", [])
            if any(("不符合" in r or "成功" in r) for r in rows):
                log("TERMINAL_STATE_SEEN")
                break

        time.sleep(3)
        shot(page, "i_final.png")
        log("CAPTURED=" + json.dumps(captured, ensure_ascii=False)[:4000])
        log("EXPLORE8_DONE")
    except Exception:
        log("ERR " + traceback.format_exc())
        shot(page, "i_error.png")
    time.sleep(60)
    ctx.close()
