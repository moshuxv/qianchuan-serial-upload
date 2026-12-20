# -*- coding: utf-8 -*-
"""探索10：监听全部响应，找出返回'不符合规范'的接口及其请求参数"""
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
    except Exception:
        pass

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
                return r
        except Exception:
            continue
    return {"drawer": False}

with sync_playwright() as p:
    ctx = p.chromium.launch_persistent_context(
        USER_DATA, headless=False, viewport={"width": 1500, "height": 950},
        args=["--disable-blink-features=AutomationControlled"])
    page = ctx.pages[0] if ctx.pages else ctx.new_page()

    interesting = []
    armed = [False]

    def on_response(resp):
        try:
            if not armed[0]:
                return
            req = resp.request
            if req.method not in ("POST", "GET", "PUT"):
                return
            ct = resp.headers.get("content-type", "")
            if "json" not in ct and "text" not in ct:
                return
            u = resp.url
            # 跳过静态资源与埋点
            if any(k in u for k in (".js", ".css", ".png", ".gif", "monitor", "log", "mcs", "slardar")):
                return
            body = ""
            try:
                body = resp.text()[:2000]
            except Exception:
                return
            if ("规范" in body or "上传" in body or '"code"' in body) and "Success" not in body[:60]:
                interesting.append({"url": u[:250], "method": req.method, "status": resp.status, "body": body[:1200]})
                log(f"HIT {resp.status} {req.method} {u[:160]}")
                log(f"  BODY {body[:800]}")
            elif '"code"' in body[:30] and ("2000" not in body[:40]):
                interesting.append({"url": u[:250], "method": req.method, "status": resp.status, "body": body[:1200]})
                log(f"ERRCODE {resp.status} {req.method} {u[:160]}")
                log(f"  BODY {body[:800]}")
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
        armed[0] = True
        log("FILE_SET & ARMED")

        for i in range(45):
            time.sleep(2)
            st = scan_frames(page)
            rows = st.get("rows", [])
            if rows and any(("不符合" in r or "成功" in r or "上传中" in r) for r in rows):
                log(f"ROWSTATE T{i*2}s " + json.dumps(st, ensure_ascii=False))
                if any(("不符合" in r or "成功" in r) for r in rows):
                    break

        time.sleep(2)
        shot(page, "j_final.png")
        log(f"TOTAL_INTERESTING={len(interesting)}")
        log("EXPLORE10_DONE")
    except Exception:
        log("ERR " + traceback.format_exc())
        shot(page, "j_error.png")
    time.sleep(60)
    ctx.close()
