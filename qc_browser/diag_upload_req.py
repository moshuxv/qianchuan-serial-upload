# -*- coding: utf-8 -*-
"""诊断千川上传请求结构：URL/method/body/分片情况/请求头，为限速方案定型"""
import os, json, time, traceback
from playwright.sync_api import sync_playwright

URL = ("https://qianchuan.jinritemai.com/tools/creative-management/video-library"
       "?aavid=1878397020984457&x_tt_random=1794387224240")
BASE = os.path.dirname(os.path.abspath(__file__))
USER_DATA = os.path.join(BASE, "browser_profile")
EXT = os.path.join(os.path.dirname(BASE), "qianchuan-serial-upload")
F = os.path.join(BASE, "ok_test.mp4")

def log(m): print(m, flush=True)

PROBE = """
// 记录所有出站上传类请求（MAIN world，add_init_script 即主世界）
window.__upLog = window.__upLog || [];
(() => {
  const origOpen = XMLHttpRequest.prototype.open;
  const origSetH = XMLHttpRequest.prototype.setRequestHeader;
  const origSend = XMLHttpRequest.prototype.send;
  XMLHttpRequest.prototype.open = function(m, u) {
    this.__q = { m: m, u: String(u), h: {}, ts: Date.now() };
    return origOpen.apply(this, arguments);
  };
  XMLHttpRequest.prototype.setRequestHeader = function(k, v) {
    try { if (this.__q) this.__q.h[k.toLowerCase()] = String(v).slice(0, 80); } catch (e) {}
    return origSetH.apply(this, arguments);
  };
  XMLHttpRequest.prototype.send = function(body) {
    try {
      if (this.__q) {
        let size = 0, kind = '';
        if (body instanceof FormData) { kind = 'FormData'; size = -1; }
        else if (body instanceof Blob || body instanceof File) { kind = body instanceof File ? 'File' : 'Blob'; size = body.size; }
        else if (body instanceof ArrayBuffer) { kind = 'ArrayBuffer'; size = body.byteLength; }
        else if (typeof body === 'string') { kind = 'string'; size = body.length; }
        if (kind) {
          this.__q.kind = kind; this.__q.size = size;
          window.__upLog.push({ t: Date.now(), ev: 'send', url: this.__q.u, method: this.__q.m,
            size: size, kind: kind, h: this.__q.h });
        }
        if (this.upload) {
          let lastP = 0;
          this.upload.addEventListener('progress', (e) => {
            if (e && e.loaded - lastP > 0) {
              lastP = e.loaded;
              window.__upLog.push({ t: Date.now(), ev: 'prog', url: this.__q.u, loaded: e.loaded, total: e.total });
            }
          });
          this.upload.addEventListener('loadend', () => {
            window.__upLog.push({ t: Date.now(), ev: 'end', url: this.__q.u, status: this.status,
              loaded: lastP });
          });
        }
      }
    } catch (e) {}
    return origSend.apply(this, arguments);
  };
  const origFetch = window.fetch;
  if (origFetch) {
    window.fetch = function(input, init) {
      try {
        const url = typeof input === 'string' ? input : (input && input.url) || '';
        const method = (init && init.method) || (input && input.method) || 'GET';
        const body = init && init.body;
        let size = 0, kind = '';
        if (body instanceof FormData) { kind = 'FormData'; size = -1; }
        else if (body instanceof Blob) { kind = 'Blob'; size = body.size; }
        else if (body instanceof ReadableStream) { kind = 'ReadableStream'; size = -2; }
        else if (body instanceof ArrayBuffer) { kind = 'ArrayBuffer'; size = body.byteLength; }
        if (kind) window.__upLog.push({ t: Date.now(), ev: 'fetch', url: url, method: method, size: size, kind: kind });
      } catch (e) {}
      return origFetch.apply(this, arguments);
    };
  }
})();
"""

with sync_playwright() as p:
    ctx = p.chromium.launch_persistent_context(
        USER_DATA, headless=False, viewport={"width": 1500, "height": 950},
        args=[f"--disable-extensions-except={EXT}", f"--load-extension={EXT}",
              "--disable-features=DisableLoadExtensionCommandLineSwitch"])
    page = ctx.pages[0] if ctx.pages else ctx.new_page()
    page.add_init_script(PROBE)
    try:
        page.goto(URL, wait_until="domcontentloaded", timeout=60000)
        btn = page.locator("button:has-text('上传视频')").first
        btn.wait_for(state="visible", timeout=90000)
        btn.click(timeout=10000)
        time.sleep(3)
        with page.expect_file_chooser(timeout=20000) as fc:
            page.get_by_text("点击上传").first.click()
        fc.value.set_files([F])
        log("FILE_SET waiting upload+confirm ...")
        # 等上传完成 + 点确定 + 抽屉关闭
        t0 = time.time()
        while time.time() - t0 < 180:
            time.sleep(3)
            try:
                lg = page.evaluate("()=>{const e=document.getElementById('qcsu-log');return e?e.textContent:''}")
                if "队列处理完毕" in lg or "完成：ok_test" in lg:
                    log(f"DONE_AT {round(time.time()-t0)}s")
                    break
            except Exception:
                pass
        time.sleep(3)
        up = page.evaluate("()=>window.__upLog||[]")
        # 汇总：只看 upload 相关（按 URL 分组打印 send/end，prog 只打首尾）
        sends = [r for r in up if r.get("ev") in ("send", "fetch")]
        ends = [r for r in up if r.get("ev") == "end"]
        progs = [r for r in up if r.get("ev") == "prog"]
        log(f"TOTAL events={len(up)} sends={len(sends)} ends={len(ends)} progs={len(progs)}")
        for r in sends:
            log("SEND " + json.dumps(r, ensure_ascii=False)[:600])
        for r in ends:
            log("END " + json.dumps(r, ensure_ascii=False)[:300])
        # progress 聚合：每个 URL 的首尾与次数
        agg = {}
        for r in progs:
            k = r["url"].split("?")[0]
            a = agg.setdefault(k, {"n": 0, "first": r, "last": r, "maxLoaded": 0})
            a["n"] += 1; a["last"] = r
            a["maxLoaded"] = max(a["maxLoaded"], r["loaded"])
        for k, a in agg.items():
            log(f"PROG {k} n={a['n']} maxLoaded={a['maxLoaded']} first={a['first']['loaded']}/{a['first']['total']} last={a['last']['loaded']}")
    except Exception:
        log("ERR " + traceback.format_exc())
    time.sleep(6)
    ctx.close()
