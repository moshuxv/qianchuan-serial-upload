# -*- coding: utf-8 -*-
"""诊断插件限速链路：postMessage → relay → background → chrome.debugger，读取 speed-result"""
import os, json, time, traceback
from playwright.sync_api import sync_playwright

URL = ("https://qianchuan.jinritemai.com/tools/creative-management/video-library"
       "?aavid=1878397020984457&x_tt_random=1794387224240")
BASE = os.path.dirname(os.path.abspath(__file__))
USER_DATA = os.path.join(BASE, "browser_profile")
EXT = os.path.join(os.path.dirname(BASE), "qianchuan-serial-upload")

def log(m): print(m, flush=True)

with sync_playwright() as p:
    ctx = p.chromium.launch_persistent_context(
        USER_DATA, headless=False, viewport={"width": 1500, "height": 950},
        args=[f"--disable-extensions-except={EXT}", f"--load-extension={EXT}",
              "--disable-features=DisableLoadExtensionCommandLineSwitch"])
    page = ctx.pages[0] if ctx.pages else ctx.new_page()
    try:
        page.goto(URL, wait_until="domcontentloaded", timeout=60000)
        page.evaluate("()=>{ window.__qcsuSpeedResult=null; window.postMessage({source:'qcsu-main',type:'speed',kbs:100},'*'); }")
        time.sleep(4)
        r1 = page.evaluate("()=>window.__qcsuSpeedResult")
        log("RESULT1 " + json.dumps(r1, ensure_ascii=False))
        # 再测解除
        page.evaluate("()=>{ window.postMessage({source:'qcsu-main',type:'speed',kbs:0},'*'); }")
        time.sleep(3)
        r2 = page.evaluate("()=>window.__qcsuSpeedResult")
        log("RESULT2 " + json.dumps(r2, ensure_ascii=False))
        # 扩展 SW 是否活着/有没有报错：列出 chrome.debugger targets
        sw = None
        for bg in ctx.background_pages:
            sw = bg
        log(f"BG_PAGE {sw is not None}")
        if sw:
            try:
                out = sw.evaluate("chrome.runtime.getManifest().version")
                log("SW_VERSION " + str(out))
            except Exception as e:
                log("SW_EVAL_ERR " + repr(e))
    except Exception:
        log("ERR " + traceback.format_exc())
    time.sleep(5)
    ctx.close()
