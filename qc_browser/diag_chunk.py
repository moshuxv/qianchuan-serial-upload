# -*- coding: utf-8 -*-
"""验证 TOS 上传接口是否接受 fetch streaming（chunked，无 Content-Length）请求"""
import os, json, time, traceback
from playwright.sync_api import sync_playwright

URL = ("https://qianchuan.jinritemai.com/tools/creative-management/video-library"
       "?aavid=1878397020984457&x_tt_random=1794387224240")
BASE = os.path.dirname(os.path.abspath(__file__))
USER_DATA = os.path.join(BASE, "browser_profile")
F = os.path.join(BASE, "ok_fresh2.mp4")   # 带时变噪点的唯一文件（避开秒传）

def log(m): print(m, flush=True)

NOISE = ("mon.", "mcs.", "abtest", "feelgood", "copilot", "mssdk", "imapi", "insight", "/list", "tnc3")

with sync_playwright() as p:
    ctx = p.chromium.launch_persistent_context(
        USER_DATA, headless=False, viewport={"width": 1500, "height": 950})
    page = ctx.pages[0] if ctx.pages else ctx.new_page()
    cap = {}
    posts = []
    def on_req(r):
        try:
            if r.method not in ("POST", "PUT"):
                return
            u = r.url
            if any(n in u for n in NOISE):
                return
            ct = (r.headers or {}).get("content-type", "")
            posts.append({"t": time.time(), "url": u, "method": r.method, "ct": ct})
            if ct.startswith("application/octet-stream") and not cap.get("url"):
                cap["url"] = u
                cap["method"] = r.method
                cap["headers"] = dict(r.headers)
        except Exception:
            pass
    page.on("request", on_req)
    try:
        page.goto(URL, wait_until="domcontentloaded", timeout=60000)
        btn = page.locator("button:has-text('上传视频')").first
        btn.wait_for(state="visible", timeout=90000)
        btn.click(timeout=10000)
        time.sleep(3)
        posts.clear()
        with page.expect_file_chooser(timeout=20000) as fc:
            page.get_by_text("点击上传").first.click()
        fc.value.set_files([F])
        log(f"FILE_SET size={os.path.getsize(F)} waiting native upload...")
        t0 = time.time()
        prog_last = ""
        while time.time() - t0 < 120:
            time.sleep(3)
            if cap.get("url") and cap.get("done"):
                break
            prog = page.evaluate("""() => {
              const els = Array.from(document.querySelectorAll('div,span'));
              for (const el of els) {
                const t = (el.textContent || '').trim();
                if (/^\\d+%$/.test(t) && el.getBoundingClientRect().width > 0) return t;
              }
              return '';
            }""")
            if prog != prog_last:
                prog_last = prog
                log(f"PROG {prog or '(none)'} t={int(time.time()-t0)}s")
            if prog == "100%":
                cap["done"] = True
        log("CAPTURED " + json.dumps({"url": (cap.get("url") or "")[:150], "method": cap.get("method"),
                                      "ct": (cap.get("headers") or {}).get("content-type")}, ensure_ascii=False))
        base_t = posts[0]["t"] if posts else 0
        for r in posts:
            log(f"POST +{round(r['t']-base_t,1)}s {r['method']} ct={r['ct'][:36]} {r['url'].split('?')[0][:140]}")
        log(f"TOTAL_POSTS={len(posts)}")
        if "url" not in cap:
            log("NO_UPLOAD_URL")
        else:
            time.sleep(2)
            res = page.evaluate("""async (info) => {
              const data = new Uint8Array(4096);
              let sent = 0;
              const stream = new ReadableStream({
                async pull(ctrl) {
                  if (sent >= data.length) { ctrl.close(); return; }
                  const n = Math.min(1024, data.length - sent);
                  ctrl.enqueue(data.slice(sent, sent + n));
                  sent += n;
                  await new Promise(r => setTimeout(r, 50)); // ≈20KB/s
                }
              });
              const t0 = performance.now();
              try {
                const resp = await fetch(info.url, {
                  method: info.method,
                  headers: { 'content-type': 'application/octet-stream' },
                  body: stream,
                  duplex: 'half',
                  credentials: 'include',
                });
                const txt = await resp.text();
                return { status: resp.status, ms: Math.round(performance.now() - t0),
                         body: txt.slice(0, 300), streamed: true };
              } catch (e) {
                return { status: -1, err: String(e) };
              }
            }""", {"url": cap["url"], "method": cap["method"]})
            log("STREAM_RESULT " + json.dumps(res, ensure_ascii=False))
            if res.get("status") in (200, 201):
                log("VERDICT: TOS ACCEPTS STREAMING -> PLAN-M FEASIBLE")
            else:
                log("VERDICT: TOS REJECTED STREAMING")
    except Exception:
        log("ERR " + traceback.format_exc())
    time.sleep(5)
    ctx.close()
