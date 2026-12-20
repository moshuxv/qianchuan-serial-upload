# -*- coding: utf-8 -*-
"""诊断：确认上传抽屉是否在 Shadow DOM 中，找出影子根深度与 input 位置"""
import os, json, time
from playwright.sync_api import sync_playwright

URL = ("https://qianchuan.jinritemai.com/tools/creative-management/video-library"
       "?aavid=1878397020984457&x_tt_random=1794387224240")
BASE = os.path.dirname(os.path.abspath(__file__))
USER_DATA = os.path.join(BASE, "browser_profile")

def log(m): print(m, flush=True)

with sync_playwright() as p:
    ctx = p.chromium.launch_persistent_context(
        USER_DATA, headless=False, viewport={"width": 1500, "height": 950})
    page = ctx.pages[0] if ctx.pages else ctx.new_page()
    page.goto(URL, wait_until="domcontentloaded", timeout=60000)
    btn = page.locator("button:has-text('上传视频')").first
    btn.wait_for(state="visible", timeout=90000)
    btn.click()
    time.sleep(4)

    info = page.evaluate("""() => {
      const out = {lightDrawer: !!document.querySelector('.oc-drawer'),
                   lightInputs: document.querySelectorAll('input[type=file]').length,
                   shadowHosts: [], deepDrawers: 0, deepInputs: 0, deepText: 0};
      const walk = (root, path) => {
        for (const el of root.querySelectorAll('*')) {
          if (el.shadowRoot) {
            const txt = el.shadowRoot.textContent || '';
            out.shadowHosts.push({
              tag: el.tagName, cls: String(el.className).slice(0,80),
              mode: 'open', hasUploadText: txt.includes('上传') || txt.includes('文件名称'),
              inputs: el.shadowRoot.querySelectorAll('input[type=file]').length
            });
            out.deepInputs += el.shadowRoot.querySelectorAll('input[type=file]').length;
            if (el.shadowRoot.querySelector('.oc-drawer')) out.deepDrawers++;
            if (txt.includes('文件名称')) out.deepText++;
            walk(el.shadowRoot, path + '>shadow');
          }
        }
      };
      walk(document, '');
      out.bodyTextHasUpload = (document.body.innerText || '').includes('上传视频');
      return out;
    }""")
    log("DIAG=" + json.dumps(info, ensure_ascii=False, indent=1))

    # Playwright 自身能否看到抽屉（会穿透影子DOM）
    try:
        cnt = page.locator(".oc-drawer").count()
        txt = page.locator(".oc-drawer").first.inner_text()[:80] if cnt else ''
        log(f"PW_DRAWER_COUNT={cnt} TEXT={txt!r}")
    except Exception as e:
        log("PW_ERR " + repr(e))
    ctx.close()
