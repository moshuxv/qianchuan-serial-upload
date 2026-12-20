# -*- coding: utf-8 -*-
"""尖锐实验：chrome.debugger 下发 offline:true，看页面是否真的断网"""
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
        time.sleep(4)  # 等 inject 的 1s 重放完成
        page.evaluate("()=>window.postMessage({source:'qcsu-main',type:'speed',kbs:-1},'*')")
        time.sleep(5)
        r = page.evaluate("()=>window.__qcsuSpeedResult")
        log("OFFLINE_SET " + json.dumps(r, ensure_ascii=False))
        # 测网络：fetch 一个千川接口
        net = page.evaluate("""async () => {
          try {
            const c = new AbortController();
            const t = setTimeout(() => c.abort(), 8000);
            const r = await fetch('/ad/api/v1/account/user/info', {signal: c.signal, cache: 'no-store'});
            clearTimeout(t);
            return {status: r.status};
          } catch (e) { return {err: String(e)}; }
        }""")
        log("NET_AFTER_OFFLINE " + json.dumps(net, ensure_ascii=False))
        verdict = "DEBUGGER NETWORK HAS EFFECT (offline worked)" if "err" in net else \
                  "DEBUGGER NETWORK COMMANDS HAVE NO EFFECT"
        log("VERDICT " + verdict)
        # 恢复
        page.evaluate("()=>window.postMessage({source:'qcsu-main',type:'speed',kbs:0},'*')")
        time.sleep(3)
        net2 = page.evaluate("""async () => {
          try {
            const r = await fetch('/ad/api/v1/account/user/info', {cache: 'no-store'});
            return {status: r.status};
          } catch (e) { return {err: String(e)}; }
        }""")
        log("NET_AFTER_RESTORE " + json.dumps(net2, ensure_ascii=False))
    except Exception:
        log("ERR " + traceback.format_exc())
    time.sleep(5)
    ctx.close()
