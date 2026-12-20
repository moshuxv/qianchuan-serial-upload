# -*- coding: utf-8 -*-
"""验证核心机制：patch input.click 能否抓到千川的游离input，并喂文件触发上传"""
import os, json, time, base64, traceback
from playwright.sync_api import sync_playwright

URL = ("https://qianchuan.jinritemai.com/tools/creative-management/video-library"
       "?aavid=1878397020984457&x_tt_random=1794387224240")
BASE = os.path.dirname(os.path.abspath(__file__))
USER_DATA = os.path.join(BASE, "browser_profile")
VIDEO = os.path.join(BASE, "ok_test.mp4")

def log(m): print(m, flush=True)

INIT = """
window.__QCSU_INPUT = null;
window.__QCSU_CLICK_COUNT = 0;
const origClick = HTMLInputElement.prototype.click;
HTMLInputElement.prototype.click = function() {
  if (this.type === 'file') {
    window.__QCSU_CLICK_COUNT++;
    window.__QCSU_INPUT = this;
    return; // 阻止原生文件框
  }
  return origClick.apply(this, arguments);
};
"""

SCAN = """() => ({
  count: (document.querySelector('.oc-create-material-submit-bar-count') || {}).textContent || '',
  btns: Array.from(document.querySelectorAll('button')).map(b => ({t:(b.textContent||'').trim(), dis: !!b.disabled || String(b.className).includes('disabled')})).filter(b => ['确定','取消'].includes(b.t)),
  rows: Array.from(document.querySelectorAll('div,tr,li')).filter(el => /ok_test\\.mp4/.test(el.textContent||'') && (el.textContent||'').length < 400).map(el => (el.innerText||'').replace(/\\s+/g,' ').trim().slice(0,140)).slice(0,3),
  hasUploading: /上传中|正在上传|%/.test(document.body.innerText || '')
})"""

with sync_playwright() as p:
    ctx = p.chromium.launch_persistent_context(
        USER_DATA, headless=False, viewport={"width": 1500, "height": 950})
    page = ctx.pages[0] if ctx.pages else ctx.new_page()
    try:
        page.add_init_script(INIT)
        page.goto(URL, wait_until="domcontentloaded", timeout=60000)
        btn = page.locator("button:has-text('上传视频')").first
        btn.wait_for(state="visible", timeout=90000)
        btn.click(timeout=10000)
        time.sleep(4)

        # 点"点击上传"（我们 patch 后会阻止原生文件框）
        page.get_by_text("点击上传").first.click()
        time.sleep(2)
        info = page.evaluate("""() => {
          const el = window.__QCSU_INPUT;
          return {
            clicks: window.__QCSU_CLICK_COUNT,
            got: !!el,
            accept: el ? el.accept : null,
            multiple: el ? el.multiple : null,
            connected: el ? el.isConnected : null,
            parent: el && el.parentElement ? el.parentElement.tagName : null
          };
        }""")
        log("PATCH_RESULT=" + json.dumps(info, ensure_ascii=False))
        log("BEFORE=" + json.dumps(page.evaluate(SCAN), ensure_ascii=False))

        if info.get("got"):
            # 把 mp4 以 base64 传进页面，构造 File 塞给千川的 input，再派发 change
            b64 = base64.b64encode(open(VIDEO, "rb").read()).decode()
            log(f"B64_LEN={len(b64)}")
            page.evaluate("""(b64) => {
              const bin = atob(b64);
              const arr = new Uint8Array(bin.length);
              for (let i = 0; i < bin.length; i++) arr[i] = bin.charCodeAt(i);
              const f = new File([arr], 'ok_test.mp4', {type: 'video/mp4'});
              const dt = new DataTransfer();
              dt.items.add(f);
              const el = window.__QCSU_INPUT;
              el.files = dt.files;
              el.dispatchEvent(new Event('change', {bubbles: true}));
            }""", b64)
            log("FILE_INJECTED")

            seen = set()
            for i in range(40):
                time.sleep(3)
                st = page.evaluate(SCAN)
                key = json.dumps(st, ensure_ascii=False)
                if key not in seen:
                    seen.add(key)
                    log(f"T{i*3}s " + json.dumps(st, ensure_ascii=False))
                if "1/100" in st["count"]:
                    log("SUCCESS_DETECTED count=1/100")
                    break
            page.screenshot(path=os.path.join(BASE, "shots", "n_success.png"))
            log("SHOT:n_success.png")
        log("MECHANISM_TEST_DONE")
    except Exception:
        log("ERR " + traceback.format_exc())
    time.sleep(30)
    ctx.close()
