# -*- coding: utf-8 -*-
"""清理测试视频：进入视频库，找到 ok_test 开头的测试视频并删除"""
import os, json, time, traceback
from playwright.sync_api import sync_playwright

URL = ("https://qianchuan.jinritemai.com/tools/creative-management/video-library"
       "?aavid=1878397020984457&x_tt_random=1794387224240")
BASE = os.path.dirname(os.path.abspath(__file__))
USER_DATA = os.path.join(BASE, "browser_profile")

def log(m): print(m, flush=True)

def shot(page, name):
    try:
        page.screenshot(path=os.path.join(BASE, "shots", name))
        log(f"SHOT:{name}")
    except Exception:
        pass

with sync_playwright() as p:
    ctx = p.chromium.launch_persistent_context(
        USER_DATA, headless=False, viewport={"width": 1500, "height": 950})
    page = ctx.pages[0] if ctx.pages else ctx.new_page()
    try:
        page.goto(URL, wait_until="domcontentloaded", timeout=60000)
        page.locator("button:has-text('上传视频')").first.wait_for(state="visible", timeout=90000)
        time.sleep(8)
        shot(page, "q_library.png")

        # 找包含 ok_test 的行，打印结构 + 找删除入口
        info = page.evaluate("""() => {
          const rows = [];
          for (const tr of document.querySelectorAll('tr')) {
            const t = (tr.innerText || '').replace(/\\s+/g,' ');
            if (/ok_test/.test(t)) {
              rows.push({
                text: t.slice(0, 120),
                hasCheckbox: !!tr.querySelector('input[type=checkbox], [class*=checkbox]'),
                buttons: Array.from(tr.querySelectorAll('button, a, span')).map(b => (b.textContent||'').trim()).filter(x => x && x.length < 12).slice(0, 10)
              });
            }
          }
          return {
            rowCount: rows.length,
            rows: rows,
            pageButtons: Array.from(document.querySelectorAll('button')).map(b => (b.textContent||'').trim()).filter(x => x && x.length < 10).slice(0, 40)
          };
        }""")
        log("ROWS=" + json.dumps(info, ensure_ascii=False, indent=1))

        if info["rowCount"] > 0:
            # 勾选测试行
            clicked = page.evaluate("""() => {
              let n = 0;
              for (const tr of document.querySelectorAll('tr')) {
                const t = tr.innerText || '';
                if (!/ok_test/.test(t)) continue;
                const cb = tr.querySelector('input[type=checkbox]');
                if (cb && !cb.checked) { cb.click(); n++; }
                else {
                  const fake = tr.querySelector('[class*=checkbox]');
                  if (fake) { fake.click(); n++; }
                }
              }
              return n;
            }""")
            log(f"CHECKED={clicked}")
            time.sleep(2)
            shot(page, "q_checked.png")

            # 找删除按钮
            delbtn = page.evaluate("""() => {
              for (const b of document.querySelectorAll('button, [class*=btn]')) {
                const t = (b.textContent||'').trim();
                if (t === '删除' || t === '批量删除') {
                  const r = b.getBoundingClientRect();
                  if (r.width > 0) return {t, x: Math.round(r.x + r.width/2), y: Math.round(r.y + r.height/2)};
                }
              }
              return null;
            }""")
            log("DELBTN=" + json.dumps(delbtn, ensure_ascii=False))
            if delbtn:
                page.mouse.click(delbtn["x"], delbtn["y"])
                time.sleep(2)
                shot(page, "q_confirm.png")
                # 确认弹窗里的确定
                ok = page.evaluate("""() => {
                  for (const b of document.querySelectorAll('button')) {
                    const t = (b.textContent||'').trim();
                    if (t === '确定' || t === '确认' || t === '删除') {
                      const r = b.getBoundingClientRect();
                      if (r.width > 0) { b.click(); return t; }
                    }
                  }
                  return null;
                }""")
                log("CONFIRM_CLICKED=" + str(ok))
                time.sleep(4)
                shot(page, "q_after_delete.png")
        log("CLEANUP_DONE")
    except Exception:
        log("ERR " + traceback.format_exc())
    time.sleep(10)
    ctx.close()
